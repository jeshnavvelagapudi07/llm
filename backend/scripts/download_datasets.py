#!/usr/bin/env python3
"""Download the public bilingual SFT datasets and normalise them into one JSONL.

Sources (both CC BY-SA 3.0, Databricks Dolly 15k and its Japanese translation):
  - databricks/databricks-dolly-15k          (English, 15k instruction/response pairs)
  - kunishou/databricks-dolly-15k-ja         (Japanese, the same 15k pairs)

Usage:
    python backend/scripts/download_datasets.py
    python backend/scripts/download_datasets.py --out backend/data/train --max-per-lang 500

Output:
    <out>/raw/...        original files, kept for re-runs (download skipped if present)
    <out>/sft.jsonl      one {"messages": [...], "lang": "en|ja", "category": "..."} per line
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

SOURCES = [
    {
        "lang": "en",
        "name": "databricks/databricks-dolly-15k",
        "file": "databricks-dolly-15k.jsonl",
        "url": "https://huggingface.co/datasets/databricks/databricks-dolly-15k/resolve/main/databricks-dolly-15k.jsonl",
        "format": "jsonl",
    },
    {
        "lang": "ja",
        "name": "kunishou/databricks-dolly-15k-ja",
        "file": "databricks-dolly-15k-ja.json",
        "url": "https://huggingface.co/datasets/kunishou/databricks-dolly-15k-ja/resolve/main/databricks-dolly-15k-ja.json",
        "format": "json",
    },
]


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  cached {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "ruri-dataset-downloader/1.0"})
    print(f"  fetching {url}")
    with urllib.request.urlopen(request, timeout=120) as response, tmp.open("wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            handle.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done / total * 100:5.1f}%  {done / 1e6:6.1f} / {total / 1e6:.1f} MB", end="")
    if total:
        print()
    tmp.replace(dest)


def load_records(path: Path, fmt: str) -> list[dict]:
    if fmt == "jsonl":
        records = []
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        return records
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise SystemExit(f"{path}: expected a JSON list, got {type(data).__name__}")
    return data


def normalise(record: dict, lang: str) -> dict | None:
    instruction = str(record.get("instruction") or "").strip()
    context = str(record.get("context") or record.get("input") or "").strip()
    response = str(record.get("response") or record.get("output") or "").strip()
    if not instruction or not response:
        return None
    user = instruction
    if context:
        user = f"{instruction}\n\n{context}"
    return {
        "messages": [
            {"role": "user", "content": user},
            {"role": "assistant", "content": response},
        ],
        "lang": lang,
        "category": str(record.get("category") or "general").strip().lower(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Download and normalise bilingual SFT data.")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parents[1] / "data" / "train"),
        help="output folder (default: backend/data/train)",
    )
    parser.add_argument("--max-per-lang", type=int, default=0, help="keep at most N rows per language (0 = all)")
    parser.add_argument("--seed", type=int, default=42, help="shuffle seed for the output JSONL")
    args = parser.parse_args()

    import random

    out_dir = Path(args.out)
    raw_dir = out_dir / "raw"
    sft_path = out_dir / "sft.jsonl"
    out_rows: list[dict] = []
    summary: dict[str, int] = {}

    for source in SOURCES:
        print(f"[{source['lang']}] {source['name']}")
        dest = raw_dir / source["file"]
        download(source["url"], dest)
        records = load_records(dest, source["format"])
        rows = [row for row in (normalise(record, source["lang"]) for record in records) if row]
        if args.max_per_lang > 0:
            rows = rows[: args.max_per_lang]
        summary[source["lang"]] = len(rows)
        out_rows.extend(rows)

    rng = random.Random(args.seed)
    rng.shuffle(out_rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    with sft_path.open("w", encoding="utf-8") as handle:
        for row in out_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"wrote {len(out_rows)} rows to {sft_path} (en={summary.get('en', 0)}, ja={summary.get('ja', 0)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
