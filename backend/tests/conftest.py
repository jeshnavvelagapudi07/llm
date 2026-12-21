from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

import numpy as np
import pytest
from PIL import Image

from app.agent import AgentService
from app.config import Settings
from app.db import Database
from app.images import GeneratedImage
from app.llm import LLMError
from app.main import Services, create_app
from app.rag import RAGService
from app.rate_limit import RateLimiter
from app.web_search import WebResult, WebSearchService

DIM = 64


class FakeEmbedder:
    def _embed_one(self, text: str) -> np.ndarray:
        vector = np.zeros(DIM, dtype=np.float32)
        for token in re.findall(r"[a-z0-9]{2,}|[\u3040-\u30ff\u4e00-\u9fff]", text.lower()):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            vector[digest[0] % DIM] += 1.0
        norm = float(np.linalg.norm(vector)) or 1.0
        return vector / norm

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._embed_one(text) for text in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed_one(text)


class FakeLLM:
    model = "fake-model"

    def __init__(self):
        self.calls: list[dict] = []
        self.fail = False
        self.reply = "Fake answer."

    async def health(self) -> tuple[bool, list[str]]:
        return (not self.fail), ["fake-model"]

    async def stream_chat(self, messages, *, tools=None, temperature=None, max_tokens=None):
        self.calls.append({"messages": messages, "tools": tools})
        if self.fail:
            raise LLMError("model offline")
        yield {"type": "delta", "content": self.reply}
        yield {"type": "done", "finish_reason": "stop", "usage": {"total_tokens": 10}}


class FakeImageService:
    def __init__(self):
        self.prompts: list[str] = []

    async def generate(self, prompt: str, aspect_ratio: str = "1:1", steps: int | None = None) -> GeneratedImage:
        self.prompts.append(prompt)
        buffer = io.BytesIO()
        Image.new("RGB", (64, 64), color=(43, 76, 155)).save(buffer, format="PNG")
        return GeneratedImage(data=buffer.getvalue(), width=64, height=64)


class FakeWebSearch:
    def __init__(self):
        self.results = [
            WebResult(
                title="Nobel Prize in Physics 2024",
                url="https://example.org/nobel-physics-2024",
                snippet="The 2024 Nobel Prize in Physics was awarded to John Hopfield and Geoffrey Hinton.",
                content="The 2024 Nobel Prize in Physics was awarded to John Hopfield and Geoffrey Hinton for foundational discoveries.",
                source="searxng",
            )
        ]
        self.queries: list[str] = []

    async def search(self, query: str, language: str = "auto") -> list[WebResult]:
        self.queries.append(query)
        return list(self.results)


@dataclass
class TestStack:
    app: object
    settings: Settings
    services: Services
    llm: FakeLLM
    web_search: FakeWebSearch
    image_service: FakeImageService


def build_stack(tmp_path, **settings_overrides) -> TestStack:
    defaults = dict(
        data_dir=tmp_path / "data",
        rag_min_score=0.30,
        rate_limit_per_minute=1000,
        rate_limit_chat_per_minute=1000,
        rate_limit_upload_per_minute=1000,
        rate_limit_image_per_minute=1000,
    )
    defaults.update(settings_overrides)
    settings = Settings(**defaults)
    settings.ensure_dirs()
    db = Database(settings.db_path)
    embedder = FakeEmbedder()
    rag = RAGService(
        db,
        embedder,
        top_k=settings.rag_top_k,
        candidate_k=settings.rag_candidate_k,
        min_score=settings.rag_min_score,
    )
    llm = FakeLLM()
    web_search = FakeWebSearch()
    image_service = FakeImageService()
    agent = AgentService(
        db=db,
        settings=settings,
        llm=llm,
        rag=rag,
        web_search=web_search,
        image_service=image_service,
    )
    services = Services(
        settings=settings,
        db=db,
        embedder=embedder,
        rag=rag,
        llm=llm,
        web_search=web_search,
        image_service=image_service,
        agent=agent,
        limiter=RateLimiter(),
    )
    app = create_app(settings, services)
    return TestStack(app=app, settings=settings, services=services, llm=llm, web_search=web_search, image_service=image_service)


@pytest.fixture
def stack(tmp_path):
    return build_stack(tmp_path)


@pytest.fixture
def client(stack):
    from fastapi.testclient import TestClient

    with TestClient(stack.app) as test_client:
        yield test_client
