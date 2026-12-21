from __future__ import annotations

import httpx
import pytest

from app.chunking import chunk_text
from app.config import Settings
from app.prompts import detect_message_language, render_system_prompt, resolve_reply_language
from app.rag import RAGService, _lexical_score
from app.safety import SafetyError, validate_image_prompt
from app.web_search import WebSearchError, WebSearchService
from conftest import FakeEmbedder
from app.db import Database


def test_chunk_text_splits_long_text_with_overlap():
    text = " ".join(f"Sentence number {i} talks about systems engineering in detail." for i in range(60))
    chunks = chunk_text(text, max_chars=400, overlap_chars=60)
    assert len(chunks) > 1
    assert all(len(chunk) <= 400 for chunk in chunks)
    assert chunks[0].startswith("Sentence number 0")
    assert all("talks about systems engineering in detail." in chunk for chunk in chunks)
    assert "Sentence number 59" in chunks[-1]


def test_lexical_score_english_and_japanese():
    assert _lexical_score("system call", "A system call requests kernel services") == 1.0
    assert _lexical_score("system call", "nothing relevant here") == 0.0
    assert _lexical_score("システムコール", "システムコールはOSの機能です") > 0.5


def test_rag_index_and_search_returns_ranked_chunk(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", rag_min_score=0.2)
    settings.ensure_dirs()
    db = Database(settings.db_path)
    rag = RAGService(db, FakeEmbedder(), top_k=2, candidate_k=12, min_score=0.2)
    rag.index_document(
        "client-a",
        filename="notes.txt",
        mime_type="text/plain",
        size_bytes=120,
        pages=[(1, "The launch codename is Project Kumo and the release date is March 14, 2027.")],
    )
    rag.index_document(
        "client-b",
        filename="other.txt",
        mime_type="text/plain",
        size_bytes=60,
        pages=[(1, "Project Kumo belongs to a different tenant.")],
    )
    assert rag.has_documents("client-a") is True
    assert rag.has_documents("nobody") is False

    hits = rag.search("client-a", "Project Kumo release date")
    assert hits
    assert hits[0].filename == "notes.txt"
    assert hits[0].page == 1
    assert all(hit.filename != "other.txt" for hit in hits)


def test_detect_message_language_and_resolution():
    assert detect_message_language("What is a system call?") == "en"
    assert detect_message_language("システムコールとは何ですか？") == "ja"
    assert detect_message_language("OSのsystem callについて教えて") == "ja"
    assert detect_message_language("2024") == "en"
    assert resolve_reply_language("ja", "English text") == "ja"
    assert resolve_reply_language("en", "日本語のテキスト") == "en"
    assert resolve_reply_language("auto", "How are you?") == "en"


def test_render_system_prompt_appends_reply_language_rule():
    common = dict(
        current_datetime="2026-12-21 19:00 UTC",
        jst_datetime="2026-12-22 04:00 JST",
        web_mode="off",
        persona="engineer",
        custom_instructions="Prefer short answers.",
        context_block="<document_context>\n[S1] note\n</document_context>",
    )
    english = render_system_prompt(language="auto", user_message="Explain quicksort in simple terms.", **common)
    assert english.rstrip().endswith("Do not reply in Japanese.")
    assert "written in English" in english
    assert "Prefer short answers." in english
    assert "Web search is turned off" in english

    japanese = render_system_prompt(language="auto", user_message="クイックソートを説明してください。", **common)
    assert "written in Japanese" in japanese
    assert "Write your entire reply in natural Japanese" in japanese

    forced = render_system_prompt(language="ja", user_message="Hello", **common)
    assert "written in Japanese" in forced


def test_validate_image_prompt():
    assert validate_image_prompt("  a  quiet   alley  ") == "a quiet alley"
    with pytest.raises(SafetyError):
        validate_image_prompt("a")
    with pytest.raises(SafetyError):
        validate_image_prompt("explicit sexual content")


@pytest.mark.asyncio
async def test_web_search_uses_searxng_and_fetches_pages():
    settings = Settings(searxng_url="http://searx.test", web_fetch_pages=1, web_max_results=3)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "searx.test":
            assert request.url.path == "/search"
            assert request.url.params["q"] == "tokyo weather"
            assert request.url.params["format"] == "json"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"title": "Tokyo forecast", "url": "http://news.test/tokyo", "content": "Sunny and mild."},
                        {"title": "Second result", "url": "http://news.test/second", "content": "Another hit."},
                    ]
                },
            )
        if request.url.host == "news.test":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<html><body><p>Sunny tomorrow.</p></body></html>")
        return httpx.Response(404)

    service = WebSearchService(settings, transport=httpx.MockTransport(handler), allow_private=True)
    results = await service.search("tokyo weather", language="en")
    assert len(results) == 2
    assert results[0].source == "searxng"
    assert results[0].title == "Tokyo forecast"
    assert results[0].content == "Sunny tomorrow."
    assert results[1].content == "Another hit."


@pytest.mark.asyncio
async def test_web_search_falls_back_to_wikipedia():
    settings = Settings(searxng_url=None, web_fetch_pages=0, web_max_results=2)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "en.wikipedia.org"
        if request.url.params.get("list") == "search":
            return httpx.Response(
                200,
                json={"query": {"search": [{"title": "Nobel Prize", "snippet": "Award <b>given</b> yearly"}]}},
            )
        if request.url.params.get("prop") == "extracts":
            return httpx.Response(
                200,
                json={"query": {"pages": {"1": {"title": "Nobel Prize", "extract": "The Nobel Prize is awarded yearly."}}}},
            )
        return httpx.Response(404)

    service = WebSearchService(settings, transport=httpx.MockTransport(handler), allow_private=True)
    results = await service.search("Nobel Prize", language="en")
    assert len(results) == 1
    assert results[0].source == "wikipedia"
    assert results[0].url.endswith("/wiki/Nobel_Prize")
    assert results[0].content == "The Nobel Prize is awarded yearly."


@pytest.mark.asyncio
async def test_web_search_raises_when_every_provider_fails():
    settings = Settings(searxng_url="http://searx.test", web_fetch_pages=0)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    service = WebSearchService(settings, transport=httpx.MockTransport(handler), allow_private=True)
    with pytest.raises(WebSearchError):
        await service.search("anything", language="en")
    with pytest.raises(WebSearchError):
        await service.search("   ", language="en")


@pytest.mark.asyncio
async def test_web_search_refuses_private_network_fetch():
    settings = Settings(searxng_url=None, web_fetch_pages=0)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"query": {"search": []}})

    service = WebSearchService(settings, transport=httpx.MockTransport(handler), allow_private=False)
    with pytest.raises(Exception):
        await service._ensure_safe_url("http://127.0.0.1/admin")
    with pytest.raises(Exception):
        await service._ensure_safe_url("file:///etc/passwd")
