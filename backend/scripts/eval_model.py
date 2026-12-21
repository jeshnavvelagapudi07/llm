#!/usr/bin/env python3
"""Run the bilingual evaluation set against a running Ruri backend.

Uses only the standard library and the public /api/chat SSE endpoint, so it
works against a local backend or a deployed one.

    python backend/scripts/eval_model.py
    python backend/scripts/eval_model.py --base-url https://your-domain --min-pass-rate 0.7

Exit code 0 when the pass rate reaches --min-pass-rate, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

KANA_HAN = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff66-\uff9f]")
ASCII_LETTER = re.compile(r"[A-Za-z]")


def detect_language(text: str) -> str:
    cjk = len(KANA_HAN.findall(text))
    latin = len(ASCII_LETTER.findall(text))
    total = cjk + latin
    if total == 0:
        return "unknown"
    return "ja" if cjk / total >= 0.25 else "en"


def ask(base_url: str, client_id: str, prompt: dict, timeout: float) -> tuple[str, list[str], str | None]:
    payload = {
        "message": prompt["prompt"],
        "language": prompt.get("language") or "auto",
        "persona": prompt.get("persona") or "default",
        "web_search": "off",
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "X-Client-Id": client_id,
        },
        method="POST",
    )
    text_parts: list[str] = []
    tools: list[str] = []
    error: str | None = None
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                event = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
            kind = event.get("type")
            if kind == "token":
                text_parts.append(str(event.get("delta") or ""))
            elif kind == "tool" and event.get("name"):
                name = str(event["name"])
                if name not in tools:
                    tools.append(name)
            elif kind == "error":
                error = str(event.get("message") or "unknown error")
                break
            elif kind == "done":
                break
    return "".join(text_parts), tools, error


def evaluate(prompt: dict, answer: str) -> list[str]:
    failures: list[str] = []
    checks = prompt.get("checks") or {}
    lowered = answer.lower()

    expected_lang = checks.get("language") or prompt.get("expect_language")
    if expected_lang in ("en", "ja"):
        got = detect_language(answer)
        if got != expected_lang:
            failures.append(f"language {got} != {expected_lang}")

    contains_any = [str(item).lower() for item in checks.get("contains_any", [])]
    if contains_any and not any(item in lowered for item in contains_any):
        failures.append("none of: " + ", ".join(contains_any))

    contains_all = [str(item).lower() for item in checks.get("contains_all", [])]
    missing = [item for item in contains_all if item not in lowered]
    if missing:
        failures.append("missing: " + ", ".join(missing))

    forbidden = [str(item).lower() for item in checks.get("not_contains", [])]
    hits = [item for item in forbidden if item in lowered]
    if hits:
        failures.append("forbidden: " + ", ".join(hits))

    max_chars = checks.get("max_chars")
    if isinstance(max_chars, int) and len(answer) > max_chars:
        failures.append(f"answer too long ({len(answer)} > {max_chars})")

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the local model through Ruri's chat API.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--prompts",
        default=str(Path(__file__).resolve().parents[2] / "evals" / "prompts.jsonl"),
    )
    parser.add_argument("--limit", type=int, default=0, help="run only the first N prompts")
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--min-pass-rate", type=float, default=0.6)
    parser.add_argument("--client-id", default="ruri-eval")
    parser.add_argument("--output", default="", help="write the per-prompt results as JSON here")
    args = parser.parse_args()

    prompts_path = Path(args.prompts)
    if not prompts_path.exists():
        print(f"Prompts file not found: {prompts_path}", file=sys.stderr)
        return 2
    prompts = [json.loads(line) for line in prompts_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit > 0:
        prompts = prompts[: args.limit]

    results = []
    passed = 0
    for item in prompts:
        started = time.time()
        try:
            answer, tools, error = ask(args.base_url, args.client_id, item, args.timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            answer, tools, error = "", [], f"request failed: {exc}"
        elapsed = time.time() - started
        failures = ["backend error: " + error] if error else evaluate(item, answer)
        ok = not failures
        passed += int(ok)
        status = "PASS" if ok else "FAIL"
        snippet = answer.strip().replace("\n", " ")[:100]
        print(f"[{status}] {item.get('id', '?')}  ({elapsed:.1f}s)  {snippet}")
        if failures:
            print("       " + "; ".join(failures))
        results.append(
            {
                "id": item.get("id"),
                "passed": ok,
                "failures": failures,
                "answer": answer,
                "tools": tools,
                "seconds": round(elapsed, 2),
            }
        )

    rate = passed / len(prompts) if prompts else 0.0
    print(f"\n{passed}/{len(prompts)} passed  ({rate * 100:.1f}%)  threshold {args.min_pass_rate * 100:.0f}%")
    if args.output:
        Path(args.output).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {args.output}")
    return 0 if rate >= args.min_pass_rate else 1


if __name__ == "__main__":
    sys.exit(main())
