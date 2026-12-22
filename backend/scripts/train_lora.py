#!/usr/bin/env python3
"""LoRA / QLoRA fine-tune Qwen2.5-3B-Instruct on the bilingual SFT JSONL.

Runs on your own GPU (RTX 4050 6 GB works with the default 4-bit mode) or on a
rented/free-tier GPU. Nothing here calls a hosted model API.

    python -m pip install -r backend/requirements-train.txt
    python backend/scripts/download_datasets.py
    python backend/scripts/train_lora.py --dry-run
    python backend/scripts/train_lora.py --output backend/data/train/lora-out

The adapter is saved in the output folder. To run it in llama.cpp either pass
the converted adapter with --lora (convert_lora_to_gguf.py) or re-run with
--merge to write a merged fp16 HF model and convert that to GGUF.

    python backend/scripts/train_lora.py --merge --output backend/data/train/lora-out
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path


def resolve_default(rel: str) -> str:
    return str(Path(__file__).resolve().parents[1] / rel)


def load_rows(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{line_no}: invalid JSON ({exc})") from exc
            messages = row.get("messages")
            if not isinstance(messages, list) or len(messages) < 2:
                raise SystemExit(f"{path}:{line_no}: expected a 'messages' list with at least 2 turns")
            if messages[-1].get("role") != "assistant" or not str(messages[-1].get("content") or "").strip():
                raise SystemExit(f"{path}:{line_no}: last message must be a non-empty assistant turn")
            rows.append(row)
    return rows


def dry_run(rows: list[dict]) -> int:
    langs: dict[str, int] = {}
    categories: dict[str, int] = {}
    for row in rows:
        langs[str(row.get("lang") or "?")] = langs.get(str(row.get("lang") or "?"), 0) + 1
        key = str(row.get("category") or "?")
        categories[key] = categories.get(key, 0) + 1
    print(f"rows: {len(rows)}")
    print(f"languages: {langs}")
    print(f"categories: {dict(sorted(categories.items()))}")
    sample = rows[0]
    print("first user message (truncated):")
    print("  " + sample["messages"][0]["content"][:200].replace("\n", " "))
    print("first assistant reply (truncated):")
    print("  " + sample["messages"][-1]["content"][:200].replace("\n", " "))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LoRA fine-tune the Ruri base model.")
    parser.add_argument("--data", default=resolve_default("data/train/sft.jsonl"), help="SFT JSONL path")
    parser.add_argument("--base-model", default="Qwen/Qwen2.5-3B-Instruct")
    parser.add_argument("--output", default=resolve_default("data/train/lora-out"))
    parser.add_argument("--epochs", type=float, default=1.0)
    parser.add_argument("--max-steps", type=int, default=0, help="stop after N optimizer steps (0 = full epochs)")
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--batch-size", type=int, default=1, help="per-device micro batch")
    parser.add_argument("--grad-accum", type=int, default=8)
    parser.add_argument("--max-length", type=int, default=768)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument("--lora-dropout", type=float, default=0.05)
    parser.add_argument(
        "--target-modules",
        default="q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--log-every", type=int, default=10)
    parser.add_argument("--save-every-steps", type=int, default=200)
    parser.add_argument("--resume", action="store_true", help="continue from an adapter already in --output")
    parser.add_argument("--no-4bit", dest="load_in_4bit", action="store_false", help="full precision LoRA instead of QLoRA")
    parser.add_argument("--merge", action="store_true", help="after training, merge the adapter into a fp16 model in <output>/merged")
    parser.add_argument("--dry-run", action="store_true", help="validate the dataset and exit before importing torch")
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto", help="training device (auto = cuda if present else cpu)")
    parser.add_argument("--config", default="", help="JSON file of argument defaults (keeps runs reproducible)")
    parser.add_argument("--metrics", default="", help="metrics JSON path (default: <output>/train_metrics.json)")
    args = parser.parse_args()
    if args.config:
        overrides = json.loads(Path(args.config).read_text(encoding="utf-8"))
        for key, value in overrides.items():
            if hasattr(args, key) and key not in ("config", "resume", "dry_run", "merge"):
                setattr(args, key, value)
    return args


def build_example(tokenizer, messages: list[dict], max_length: int):
    prompt_ids = tokenizer.apply_chat_template(
        messages[:-1], tokenize=True, add_generation_prompt=True
    )
    if not isinstance(prompt_ids, list):
        prompt_ids = list(prompt_ids["input_ids"])
    response_ids = tokenizer(messages[-1]["content"], add_special_tokens=False).input_ids
    tail: list[int] = []
    end_token = getattr(tokenizer, "eos_token_id", None)
    for candidate in ("<|im_end|>",):
        try:
            token_id = tokenizer.convert_tokens_to_ids(candidate)
        except Exception:
            token_id = None
        if isinstance(token_id, int) and token_id >= 0 and token_id != getattr(tokenizer, "unk_token_id", -1):
            end_token = token_id
            break
    if isinstance(end_token, int) and end_token >= 0:
        tail = [end_token]
    input_ids = (prompt_ids + response_ids + tail)[:max_length]
    labels = ([-100] * len(prompt_ids) + response_ids + tail)[:max_length]
    return input_ids, labels


def collate(batch: list[tuple[list[int], list[int]]], pad_id: int) -> dict:
    import torch

    width = max(len(ids) for ids, _ in batch)
    input_ids = torch.full((len(batch), width), pad_id, dtype=torch.long)
    labels = torch.full((len(batch), width), -100, dtype=torch.long)
    attention = torch.zeros((len(batch), width), dtype=torch.long)
    for row, (ids, labs) in enumerate(batch):
        input_ids[row, : len(ids)] = torch.tensor(ids, dtype=torch.long)
        labels[row, : len(labs)] = torch.tensor(labs, dtype=torch.long)
        attention[row, : len(ids)] = 1
    return {"input_ids": input_ids, "labels": labels, "attention_mask": attention}


def main() -> int:
    args = parse_args()
    data_path = Path(args.data)
    if not data_path.exists():
        print(f"Dataset not found: {data_path}. Run backend/scripts/download_datasets.py first.", file=sys.stderr)
        return 2
    rows = load_rows(data_path)
    if not rows:
        print(f"Dataset is empty: {data_path}", file=sys.stderr)
        return 2
    if args.dry_run:
        return dry_run(rows)

    try:
        import torch
        from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
            get_cosine_schedule_with_warmup,
        )
    except ImportError as exc:
        print(
            "Training dependencies are missing. Install them with:\n"
            "  python -m pip install -r backend/requirements-train.txt\n"
            f"({exc})",
            file=sys.stderr,
        )
        return 2

    device = torch.device("cuda" if args.device == "auto" and torch.cuda.is_available() else args.device)
    if args.device == "auto" and not torch.cuda.is_available():
        device = torch.device("cpu")
    if device.type == "cuda" and not torch.cuda.is_available():
        print("No CUDA GPU found. Use --device cpu for a smoke test, or run on your RTX 4050 or a cloud GPU.", file=sys.stderr)
        return 2
    if device.type == "cpu" and args.load_in_4bit:
        args.load_in_4bit = False
    if device.type == "cpu":
        print("training on CPU: smoke test only (use a GPU for the full run)", flush=True)

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    bf16 = device.type == "cuda" and torch.cuda.is_bf16_supported()

    tokenizer = AutoTokenizer.from_pretrained(args.base_model, use_fast=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    examples = []
    skipped = 0
    for row in rows:
        try:
            ids, labs = build_example(tokenizer, row["messages"], args.max_length)
        except Exception:
            skipped += 1
            continue
        if labs and any(label != -100 for label in labs):
            examples.append((ids, labs))
    if not examples:
        print("No usable training examples after tokenisation (try a larger --max-length).", file=sys.stderr)
        return 2
    print(f"tokenised {len(examples)} examples (skipped {skipped}), max_length={args.max_length}", flush=True)

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    has_adapter = (output_dir / "adapter_config.json").exists()

    if args.load_in_4bit and device.type == "cuda":
        bnb = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16 if bf16 else torch.float16,
        )
        base = AutoModelForCausalLM.from_pretrained(
            args.base_model, quantization_config=bnb, device_map={"": 0}
        )
        base = prepare_model_for_kbit_training(base, use_gradient_checkpointing=True)
    elif device.type == "cuda":
        base = AutoModelForCausalLM.from_pretrained(
            args.base_model, torch_dtype=torch.bfloat16 if bf16 else torch.float16, device_map={"": 0}
        )
        base.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    else:
        base = AutoModelForCausalLM.from_pretrained(args.base_model, torch_dtype=torch.float32)
        base = base.to(device)
        base.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    base.config.use_cache = False

    if args.resume and has_adapter:
        model = PeftModel.from_pretrained(base, str(output_dir), is_trainable=True)
        print(f"resumed adapter from {output_dir}", flush=True)
    else:
        lora_config = LoraConfig(
            r=args.lora_r,
            lora_alpha=args.lora_alpha,
            lora_dropout=args.lora_dropout,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=[name.strip() for name in args.target_modules.split(",") if name.strip()],
        )
        model = get_peft_model(base, lora_config)
    model.print_trainable_parameters()

    steps_per_epoch = math.ceil(len(examples) / (args.batch_size * args.grad_accum))
    total_steps = max(1, int(steps_per_epoch * args.epochs))
    if args.max_steps > 0:
        total_steps = min(total_steps, args.max_steps)

    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad], lr=args.lr, weight_decay=0.01
    )
    warmup = max(1, int(total_steps * 0.03))
    scheduler = get_cosine_schedule_with_warmup(optimizer, num_warmup_steps=warmup, num_training_steps=total_steps)
    use_cuda_amp = device.type == "cuda"
    use_fp16 = use_cuda_amp and not bf16
    scaler = torch.amp.GradScaler("cuda", enabled=use_fp16)
    amp_dtype = torch.bfloat16 if bf16 else torch.float16
    if use_cuda_amp:
        def amp_context():
            return torch.autocast(device_type="cuda", dtype=amp_dtype)
    else:
        from contextlib import nullcontext

        def amp_context():
            return nullcontext()

    model.train()
    rng = random.Random(args.seed)
    step = 0
    micro = 0
    seen = 0
    running_loss = 0.0
    steps_since_log = 0
    loss_history: list[dict] = []
    started = time.time()
    optimizer.zero_grad(set_to_none=True)

    while step < total_steps:
        rng.shuffle(examples)
        for start in range(0, len(examples), args.batch_size):
            if step >= total_steps:
                break
            batch_rows = examples[start : start + args.batch_size]
            batch = collate(batch_rows, tokenizer.pad_token_id)
            batch = {key: value.to(device) for key, value in batch.items()}
            with amp_context():
                loss = model(**batch).loss / args.grad_accum
            scaler.scale(loss).backward()
            running_loss += float(loss.detach().item()) * args.grad_accum
            seen += len(batch_rows)
            micro += 1
            if micro % args.grad_accum == 0:
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                step += 1
                steps_since_log += 1
                if step % args.log_every == 0 or step == total_steps:
                    avg = running_loss / max(1, steps_since_log * args.grad_accum)
                    lr_now = scheduler.get_last_lr()[0]
                    print(
                        f"step {step}/{total_steps}  loss {avg:.4f}  lr {lr_now:.2e}  examples {seen}",
                        flush=True,
                    )
                    loss_history.append({"step": step, "loss": round(avg, 4), "lr": lr_now, "examples": seen})
                    running_loss = 0.0
                    steps_since_log = 0
                if args.save_every_steps and step % args.save_every_steps == 0 and step < total_steps:
                    model.save_pretrained(str(output_dir))
                    tokenizer.save_pretrained(str(output_dir))
                    print(f"saved adapter at step {step} -> {output_dir}", flush=True)

    model.save_pretrained(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))
    print(f"saved adapter -> {output_dir}", flush=True)

    metrics_path = Path(args.metrics) if args.metrics else output_dir / "train_metrics.json"
    metrics = {
        "base_model": args.base_model,
        "data": str(data_path),
        "device": device.type,
        "kind": "smoke" if device.type == "cpu" else "gpu",
        "seed": args.seed,
        "hyperparameters": {
            "epochs": args.epochs,
            "lr": args.lr,
            "batch_size": args.batch_size,
            "grad_accum": args.grad_accum,
            "max_length": args.max_length,
            "lora_r": args.lora_r,
            "lora_alpha": args.lora_alpha,
            "lora_dropout": args.lora_dropout,
            "target_modules": args.target_modules,
            "load_in_4bit": args.load_in_4bit,
            "max_steps": args.max_steps,
        },
        "examples_tokenized": len(examples),
        "examples_skipped": skipped,
        "steps": step,
        "seconds": round(time.time() - started, 1),
        "loss_history": loss_history,
    }
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"saved metrics -> {metrics_path}", flush=True)

    if args.merge:
        print("merging adapter into a fp16 model (needs ~8 GB RAM/VRAM)...", flush=True)
        merged_dir = output_dir / "merged"
        base_fp16 = AutoModelForCausalLM.from_pretrained(
            args.base_model, torch_dtype=torch.float16, low_cpu_mem_usage=True, device_map={"": "cpu"}
        )
        merged = PeftModel.from_pretrained(base_fp16, str(output_dir)).merge_and_unload()
        merged.save_pretrained(str(merged_dir), safe_serialization=True)
        tokenizer.save_pretrained(str(merged_dir))
        print(f"saved merged model -> {merged_dir}", flush=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
