from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from .chunking import chunk_pages
from .db import Database
from .embeddings import Embedder
from .safety import contains_japanese


@dataclass
class RetrievedChunk:
    id: str
    document_id: str
    filename: str
    chunk_index: int
    page: int | None
    content: str
    score: float
    vector_score: float


def _lexical_score(query: str, content: str) -> float:
    q = query.lower().strip()
    c = content.lower()
    if not q:
        return 0.0
    if contains_japanese(q):
        compact = re.sub(r"\s+", "", q)
        if len(compact) < 2:
            return 0.0
        bigrams = {compact[i : i + 2] for i in range(len(compact) - 1)}
        return sum(1 for gram in bigrams if gram in c) / max(1, len(bigrams))
    tokens = {token for token in re.findall(r"[a-z0-9]{2,}", q)}
    if not tokens:
        return 0.0
    return sum(1 for token in tokens if token in c) / len(tokens)


class RAGService:
    def __init__(
        self,
        db: Database,
        embedder: Embedder,
        *,
        top_k: int = 4,
        candidate_k: int = 12,
        min_score: float = 0.28,
    ):
        self.db = db
        self.embedder = embedder
        self.top_k = top_k
        self.candidate_k = candidate_k
        self.min_score = min_score

    def index_document(
        self,
        client_id: str,
        *,
        filename: str,
        mime_type: str,
        size_bytes: int,
        pages: list[tuple[int | None, str]],
    ) -> dict:
        raw_chunks = chunk_pages(pages)
        if not raw_chunks:
            raise ValueError("No readable text was found in this file.")
        embeddings = self.embedder.embed_documents([content for _, content in raw_chunks])
        chunks = [
            (page, content, embeddings[index])
            for index, (page, content) in enumerate(raw_chunks)
        ]
        return self.db.add_document_with_chunks(
            client_id,
            filename=filename,
            mime_type=mime_type,
            size_bytes=size_bytes,
            chunks=chunks,
        )

    def search(
        self,
        client_id: str,
        query: str,
        *,
        top_k: int | None = None,
        min_score: float | None = None,
    ) -> list[RetrievedChunk]:
        query = query.strip()
        if not query:
            return []
        rows = self.db.get_chunks_for_client(client_id)
        if not rows:
            return []

        query_vector = np.asarray(self.embedder.embed_query(query), dtype=np.float32)
        query_norm = float(np.linalg.norm(query_vector)) or 1.0
        scored: list[tuple[float, float, dict]] = []
        for row in rows:
            vector = row["embedding"]
            denom = (float(np.linalg.norm(vector)) or 1.0) * query_norm
            cosine = float(np.dot(query_vector, vector) / denom)
            scored.append((cosine, cosine, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        candidates = scored[: max(self.candidate_k, (top_k or self.top_k) * 3)]

        threshold = self.min_score if min_score is None else min_score
        limit = top_k or self.top_k
        results: list[RetrievedChunk] = []
        ranked: list[tuple[float, float, dict]] = []
        for cosine, _unused, row in candidates:
            lexical = _lexical_score(query, row["content"])
            score = 0.90 * max(0.0, cosine) + 0.10 * lexical
            ranked.append((score, cosine, row))
        ranked.sort(key=lambda item: item[0], reverse=True)

        for score, cosine, row in ranked:
            if score < threshold:
                continue
            results.append(
                RetrievedChunk(
                    id=row["id"],
                    document_id=row["document_id"],
                    filename=row["filename"],
                    chunk_index=row["chunk_index"],
                    page=row["page"],
                    content=row["content"],
                    score=round(float(score), 4),
                    vector_score=round(float(cosine), 4),
                )
            )
            if len(results) >= limit:
                break
        return results

    def has_documents(self, client_id: str) -> bool:
        return bool(self.db.list_documents(client_id))
