"""Run the Ruri LoRA fine-tune on a Modal GPU (free credits) instead of your laptop.

    pip install modal
    modal token new
    python backend/scripts/download_datasets.py
    modal volume create ruri-train
    modal volume put ruri-train backend/data/train/sft.jsonl /sft.jsonl
    modal run modal/train_lora.py --epochs 1 --merge
    modal volume get ruri-train lora-out backend/data/train/lora-out --force

Then convert the merged model to GGUF (see README) or copy the adapter to your server.
"""

from __future__ import annotations

import pathlib
import sys

import modal

APP_NAME = "ruri-train"
GPU = "A10G"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA_VOLUME = "ruri-train"

train_image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.4.1",
        "transformers>=4.44",
        "peft>=0.12",
        "accelerate>=0.33",
        "bitsandbytes>=0.43",
        "sentencepiece>=0.2",
        "huggingface_hub",
    )
    .env({"HF_HOME": "/cache"})
    .add_local_file(
        str(REPO_ROOT / "backend" / "scripts" / "train_lora.py"),
        "/train_lora.py",
    )
)

cache_volume = modal.Volume.from_name("ruri-hf-cache", create_if_missing=True)
data_volume = modal.Volume.from_name(DATA_VOLUME, create_if_missing=True)
app = modal.App(APP_NAME)


@app.function(
    image=train_image,
    gpu=GPU,
    volumes={"/cache": cache_volume, "/data": data_volume},
    timeout=60 * 60 * 4,
)
def train(
    epochs: float = 1.0,
    max_length: int = 768,
    batch_size: int = 4,
    grad_accum: int = 4,
    lr: float = 1e-4,
    merge: bool = False,
    max_steps: int = 0,
) -> None:
    import subprocess

    command = [
        sys.executable,
        "/train_lora.py",
        "--data",
        "/data/sft.jsonl",
        "--output",
        "/data/lora-out",
        "--epochs",
        str(epochs),
        "--max-length",
        str(max_length),
        "--batch-size",
        str(batch_size),
        "--grad-accum",
        str(grad_accum),
        "--lr",
        str(lr),
    ]
    if max_steps:
        command += ["--max-steps", str(max_steps)]
    if merge:
        command.append("--merge")
    subprocess.run(command, check=True)
    data_volume.commit()


@app.local_entrypoint()
def main(
    epochs: float = 1.0,
    max_length: int = 768,
    batch_size: int = 4,
    grad_accum: int = 4,
    lr: float = 1e-4,
    merge: bool = False,
    max_steps: int = 0,
) -> None:
    train.remote(
        epochs=epochs,
        max_length=max_length,
        batch_size=batch_size,
        grad_accum=grad_accum,
        lr=lr,
        merge=merge,
        max_steps=max_steps,
    )
    print("training finished. fetch the result with:")
    print(f"  modal volume get {DATA_VOLUME} lora-out backend/data/train/lora-out --force")
