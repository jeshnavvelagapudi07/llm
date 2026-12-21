from __future__ import annotations

import json

from conftest import build_stack

CLIENT_A = {"X-Client-Id": "client-a"}
CLIENT_B = {"X-Client-Id": "client-b"}


def parse_sse(text: str) -> list[dict]:
    events: list[dict] = []
    for line in text.splitlines():
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    return events


def test_health_reports_services(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["llm_online"] is True
    assert body["model"] == "qwen2.5-3b-instruct"
    assert body["features"]["bilingual"] == ["en", "ja"]
    assert body["image_backend"] == "local"
    assert client.get("/api/health/live").json() == {"status": "ok"}


def test_health_degraded_when_model_is_down(client, stack):
    stack.llm.fail = True
    body = client.get("/api/health").json()
    assert body["status"] == "degraded"
    assert body["llm_online"] is False


def test_preferences_defaults_and_update(client):
    defaults = client.get("/api/preferences", headers=CLIENT_A).json()
    assert defaults["language"] == "auto"
    assert defaults["web_search"] == "auto"
    assert defaults["persona"] == "default"
    assert defaults["theme"] == "system"

    updated = client.put(
        "/api/preferences",
        headers=CLIENT_A,
        json={"language": "ja", "persona": "engineer", "theme": "dark", "ui_language": "ja"},
    ).json()
    assert updated["language"] == "ja"
    assert updated["persona"] == "engineer"
    assert updated["theme"] == "dark"
    assert updated["ui_language"] == "ja"

    other = client.get("/api/preferences", headers=CLIENT_B).json()
    assert other["language"] == "auto"


def test_upload_document_then_chat_with_citation(client, stack):
    doc_text = (
        "Ruri Handbook. The internal codename for the launch is Project Kumo. "
        "Project Kumo release date is March 14, 2027. Onboarding mentor is Aiko Tanaka."
    )
    upload = client.post(
        "/api/documents",
        headers=CLIENT_A,
        files={"file": ("handbook.txt", doc_text.encode("utf-8"), "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    document = upload.json()
    assert document["filename"] == "handbook.txt"
    assert document["chunk_count"] >= 1

    listing = client.get("/api/documents", headers=CLIENT_A).json()["documents"]
    assert [d["id"] for d in listing] == [document["id"]]
    assert client.get("/api/documents", headers=CLIENT_B).json()["documents"] == []

    response = client.post(
        "/api/chat",
        headers=CLIENT_A,
        json={"message": "When is the Project Kumo release date?", "web_search": "off"},
    )
    assert response.status_code == 200
    events = parse_sse(response.text)
    kinds = [event["type"] for event in events]
    assert kinds[0] == "meta"
    assert "sources" in kinds
    assert "token" in kinds
    assert kinds[-1] == "done"

    sources = [s for event in events if event["type"] == "sources" for s in event["sources"]]
    assert sources[0]["id"] == "S1"
    assert sources[0]["kind"] == "document"
    assert sources[0]["title"] == "handbook.txt"

    llm_system = stack.llm.calls[-1]["messages"][0]["content"]
    assert "<document_context>" in llm_system
    assert "Project Kumo" in llm_system

    conversation_id = events[0]["conversation_id"]
    history = client.get(f"/api/conversations/{conversation_id}", headers=CLIENT_A).json()
    assert [m["role"] for m in history["messages"]] == ["user", "assistant"]
    assert history["messages"][1]["content"] == "Fake answer."

    assert client.get(f"/api/conversations/{conversation_id}", headers=CLIENT_B).status_code == 404
    assert client.delete(f"/api/documents/{document['id']}", headers=CLIENT_B).status_code == 404
    assert client.delete(f"/api/documents/{document['id']}", headers=CLIENT_A).json() == {"ok": True}


def test_chat_language_directive_follows_message_script(client, stack):
    client.post("/api/chat", headers=CLIENT_A, json={"message": "Explain TCP congestion control.", "web_search": "off"})
    english_system = stack.llm.calls[-1]["messages"][0]["content"]
    assert "written in English" in english_system
    assert "Do not reply in Japanese" in english_system

    client.post("/api/chat", headers=CLIENT_A, json={"message": "TCPの輻輳制御を説明してください。", "web_search": "off"})
    japanese_system = stack.llm.calls[-1]["messages"][0]["content"]
    assert "written in Japanese" in japanese_system


def test_chat_web_search_prepass_emits_sources_and_tool(client, stack):
    response = client.post(
        "/api/chat",
        headers=CLIENT_A,
        json={"message": "Who won the 2024 Nobel Prize in Physics?", "web_search": "on"},
    )
    events = parse_sse(response.text)
    tool_events = [e for e in events if e["type"] == "tool" and e["name"] == "web_search"]
    assert [e["status"] for e in tool_events] == ["running", "done"]
    sources = [s for event in events if event["type"] == "sources" for s in event["sources"]]
    assert sources[0]["id"] == "W1"
    assert sources[0]["kind"] == "web"
    assert sources[0]["url"] == "https://example.org/nobel-physics-2024"
    system = stack.llm.calls[-1]["messages"][0]["content"]
    assert "<web_context>" in system
    assert "Hopfield" in system


def test_conversation_rename_and_delete(client):
    response = client.post("/api/chat", headers=CLIENT_A, json={"message": "Hello there", "web_search": "off"})
    conversation_id = parse_sse(response.text)[0]["conversation_id"]

    renamed = client.patch(f"/api/conversations/{conversation_id}", headers=CLIENT_A, json={"title": "Renamed"}).json()
    assert renamed["title"] == "Renamed"

    listed = client.get("/api/conversations", headers=CLIENT_A).json()["conversations"]
    assert listed[0]["title"] == "Renamed"
    assert client.delete(f"/api/conversations/{conversation_id}", headers=CLIENT_B).status_code == 404
    assert client.delete(f"/api/conversations/{conversation_id}", headers=CLIENT_A).json() == {"ok": True}
    assert client.get("/api/conversations", headers=CLIENT_A).json()["conversations"] == []


def test_chat_unknown_conversation_returns_error_event(client):
    response = client.post(
        "/api/chat",
        headers=CLIENT_A,
        json={"conversation_id": "missing", "message": "Hello", "web_search": "off"},
    )
    events = parse_sse(response.text)
    assert events[0]["type"] == "error"
    assert events[0]["code"] == "conversation_not_found"


def test_upload_rejects_empty_and_unsupported_files(client):
    empty = client.post(
        "/api/documents",
        headers=CLIENT_A,
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty.status_code == 400
    unsupported = client.post(
        "/api/documents",
        headers=CLIENT_A,
        files={"file": ("image.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    )
    assert unsupported.status_code == 400


def test_image_generation_and_fetch(client, stack):
    response = client.post(
        "/api/images/generate",
        headers=CLIENT_A,
        json={"prompt": "A quiet Tokyo alley after rain, glowing lanterns", "aspect_ratio": "16:9"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["image"]["width"] == 64
    assert body["image"]["url"] == f"/api/images/{body['image']['id']}"
    assert stack.image_service.prompts == ["A quiet Tokyo alley after rain, glowing lanterns"]

    image_response = client.get(body["image"]["url"])
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/png"
    assert image_response.content[:8] == b"\x89PNG\r\n\x1a\n"

    history = client.get(f"/api/conversations/{body['conversation_id']}", headers=CLIENT_A).json()
    assert history["messages"][1]["images"][0]["id"] == body["image"]["id"]


def test_image_generation_rejects_disallowed_prompt(client, stack):
    response = client.post(
        "/api/images/generate",
        headers=CLIENT_A,
        json={"prompt": "explicit sexual content", "aspect_ratio": "1:1"},
    )
    assert response.status_code == 400
    assert stack.image_service.prompts == []


def test_image_generation_returns_502_when_backend_fails(stack):
    from fastapi.testclient import TestClient

    async def boom(prompt, aspect_ratio="1:1", steps=None):
        from app.images import ImageError

        raise ImageError("GPU box is offline")

    stack.services.image_service.generate = boom
    with TestClient(stack.app) as client:
        response = client.post(
            "/api/images/generate",
            headers=CLIENT_A,
            json={"prompt": "A mountain at sunrise", "aspect_ratio": "1:1"},
        )
    assert response.status_code == 502
    assert "GPU box is offline" in response.json()["detail"]


def test_chat_rate_limit_returns_429(tmp_path):
    from fastapi.testclient import TestClient

    stack = build_stack(tmp_path, rate_limit_chat_per_minute=1)
    with TestClient(stack.app) as client:
        first = client.post("/api/chat", headers=CLIENT_A, json={"message": "Hi", "web_search": "off"})
        assert first.status_code == 200
        second = client.post("/api/chat", headers=CLIENT_A, json={"message": "Again", "web_search": "off"})
        assert second.status_code == 429
        assert second.headers["Retry-After"] == "60"
        other = client.post("/api/chat", headers=CLIENT_B, json={"message": "Hi", "web_search": "off"})
        assert other.status_code == 200


def test_chat_validation_rejects_blank_message(client):
    response = client.post("/api/chat", headers=CLIENT_A, json={"message": "", "web_search": "off"})
    assert response.status_code == 422
