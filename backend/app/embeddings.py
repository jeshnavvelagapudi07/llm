from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np
from tokenizers import Tokenizer

from .config import Settings

DOCUMENT_PREFIX = "検索文書: "
QUERY_PREFIX = "検索クエリ: "


class Embedder(Protocol):
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _download_file(url: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    for _attempt in range(3):
        resume_from = temporary.stat().st_size if temporary.exists() else 0
        headers = {"User-Agent": "Ruri/1.0"}
        if resume_from:
            headers["Range"] = f"bytes={resume_from}-"
        try:
            with httpx.stream(
                "GET",
                url,
                headers=headers,
                follow_redirects=True,
                timeout=httpx.Timeout(120.0, connect=15.0),
            ) as response:
                response.raise_for_status()
                mode = "ab" if resume_from and response.status_code == 206 else "wb"
                with temporary.open(mode) as handle:
                    for chunk in response.iter_bytes(chunk_size=256 * 1024):
                        if chunk:
                            handle.write(chunk)
            if temporary.exists() and temporary.stat().st_size > 0:
                temporary.replace(destination)
                return destination
        except httpx.HTTPError:
            continue
    raise RuntimeError(
        f"Could not download {url}. Download it manually and set EMBEDDING_MODEL_PATH / EMBEDDING_TOKENIZER_PATH."
    )


class OnnxRuriEmbedder:
    def __init__(self, settings: Settings, batch_size: int = 4):
        self.model_id = settings.embedding_model_id
        self.model_file = settings.embedding_model_file
        self.cache_dir = Path(settings.resolved_embedding_cache_dir)
        self.model_path_override = settings.embedding_model_path
        self.tokenizer_path_override = settings.embedding_tokenizer_path
        self.max_length = settings.embedding_max_length
        self.dim = settings.embedding_dim
        self.batch_size = batch_size
        self._tokenizer: Tokenizer | None = None
        self._session = None

    def _resolve_file(self, filename: str, override: Path | None) -> Path:
        if override is not None:
            path = Path(override)
            if path.is_file():
                return path
            raise RuntimeError(f"Configured embedding file does not exist: {path}")
        target = self.cache_dir / Path(filename).name
        if target.is_file() and target.stat().st_size > 0:
            return target
        url = f"https://huggingface.co/{self.model_id}/resolve/main/{filename}"
        return _download_file(url, target)

    def _ensure_loaded(self) -> None:
        if self._tokenizer is not None and self._session is not None:
            return

        import onnxruntime as ort

        tokenizer_path = self._resolve_file("tokenizer.json", self.tokenizer_path_override)
        model_path = self._resolve_file(self.model_file, self.model_path_override)

        tokenizer = Tokenizer.from_file(str(tokenizer_path))
        tokenizer.enable_truncation(max_length=self.max_length)
        tokenizer.no_padding()

        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
        session = ort.InferenceSession(
            str(model_path),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self._tokenizer = tokenizer
        self._session = session

    @property
    def _pad_id(self) -> int:
        assert self._tokenizer is not None
        for token in ("<pad>", "[PAD]"):
            token_id = self._tokenizer.token_to_id(token)
            if token_id is not None:
                return token_id
        return 0

    def _embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)

        self._ensure_loaded()
        assert self._tokenizer is not None
        assert self._session is not None

        input_names = {item.name for item in self._session.get_inputs()}
        pad_id = self._pad_id
        vectors: list[np.ndarray] = []

        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            encodings = self._tokenizer.encode_batch(batch)
            max_len = max(len(enc.ids) for enc in encodings)
            input_ids = np.full((len(batch), max_len), pad_id, dtype=np.int64)
            attention_mask = np.zeros((len(batch), max_len), dtype=np.int64)
            for row, enc in enumerate(encodings):
                length = len(enc.ids)
                input_ids[row, :length] = enc.ids
                attention_mask[row, :length] = 1

            feeds: dict[str, np.ndarray] = {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
            }
            if "token_type_ids" in input_names:
                feeds["token_type_ids"] = np.zeros_like(input_ids)
            if "position_ids" in input_names:
                feeds["position_ids"] = np.arange(max_len, dtype=np.int64)[None, :].repeat(len(batch), axis=0)
            feeds = {name: value for name, value in feeds.items() if name in input_names}

            outputs = self._session.run(None, feeds)
            hidden = None
            for output in outputs:
                arr = np.asarray(output)
                if arr.ndim == 3:
                    hidden = arr
                    break
            if hidden is None:
                raise RuntimeError("Embedding model did not return a token-level hidden state.")

            mask = attention_mask[..., None].astype(np.float32)
            summed = (hidden * mask).sum(axis=1)
            counts = np.clip(mask.sum(axis=1), 1e-9, None)
            pooled = summed / counts
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            pooled = pooled / np.clip(norms, 1e-9, None)
            vectors.append(pooled.astype(np.float32))

        return np.concatenate(vectors, axis=0)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed_texts([f"{DOCUMENT_PREFIX}{text}" for text in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed_texts([f"{QUERY_PREFIX}{text}"])[0]
