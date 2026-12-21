from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from .agent import AgentService, ConversationNotFound, make_title
from .config import Settings, get_settings
from .db import Database
from .documents import extract_pages, guess_mime_type, safe_filename
from .embeddings import Embedder, OnnxRuriEmbedder
from .images import ImageError, ImageService, create_image_service, store_image
from .llm import LLMClient
from .rag import RAGService
from .rate_limit import RateLimiter
from .safety import SafetyError, validate_image_prompt
from .schemas import (
    ChatRequest,
    ConversationUpdate,
    ImageGenerateRequest,
    PreferencesUpdate,
)
from .web_search import WebSearchService

logger = logging.getLogger("ruri")


@dataclass
class Services:
    settings: Settings
    db: Database
    embedder: Embedder
    rag: RAGService
    llm: LLMClient
    web_search: WebSearchService
    image_service: ImageService
    agent: AgentService
    limiter: RateLimiter


def build_services(settings: Settings) -> Services:
    settings.ensure_dirs()
    db = Database(settings.db_path)
    embedder = OnnxRuriEmbedder(settings)
    rag = RAGService(
        db,
        embedder,
        top_k=settings.rag_top_k,
        candidate_k=settings.rag_candidate_k,
        min_score=settings.rag_min_score,
    )
    llm = LLMClient(settings)
    web_search = WebSearchService(settings)
    image_service = create_image_service(settings)
    agent = AgentService(
        db=db,
        settings=settings,
        llm=llm,
        rag=rag,
        web_search=web_search,
        image_service=image_service,
    )
    return Services(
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


def get_client_id(
    request: Request,
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> str:
    raw = (x_client_id or request.cookies.get("ruri_client") or "anonymous").strip()
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", raw)[:64]
    return safe or "anonymous"


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _check_limit(services: Services, client_id: str, bucket: str, limit: int) -> None:
    if not services.limiter.allow(f"{bucket}:{client_id}", limit):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a minute and try again.",
            headers={"Retry-After": "60"},
        )


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()
    app = FastAPI(
        title="Ruri API",
        version="0.1.0",
        description="Self-hosted bilingual AI assistant: local LLM, RAG, agent tools, web search, and image generation.",
    )
    app.state.services = services or build_services(settings)

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/")
    async def root() -> dict:
        return {
            "name": "Ruri",
            "description": "Self-hosted bilingual AI assistant",
            "docs": "/docs",
            "health": "/api/health",
        }

    @app.get("/api/health/live")
    async def health_live() -> dict:
        return {"status": "ok"}

    @app.get("/api/health")
    async def health() -> dict:
        svc = app.state.services
        llm_online, models = await svc.llm.health()
        return {
            "status": "ok" if llm_online else "degraded",
            "llm_online": llm_online,
            "model": svc.settings.llm_model,
            "models_served": models,
            "embedding_model": svc.settings.embedding_model_id,
            "web_search": "searxng" if svc.settings.searxng_url else "wikipedia-fallback",
            "image_backend": svc.settings.image_backend,
            "features": {
                "streaming": True,
                "rag": True,
                "web_search": True,
                "agent_tools": True,
                "image_generation": True,
                "bilingual": ["en", "ja"],
            },
        }

    @app.get("/api/preferences")
    async def get_preferences(client_id: str = Depends(get_client_id)) -> dict:
        return app.state.services.db.get_preferences(client_id)

    @app.put("/api/preferences")
    async def put_preferences(
        payload: PreferencesUpdate,
        client_id: str = Depends(get_client_id),
    ) -> dict:
        patch = payload.model_dump(exclude_none=True)
        return app.state.services.db.update_preferences(client_id, patch)

    @app.get("/api/conversations")
    async def list_conversations(client_id: str = Depends(get_client_id)) -> dict:
        conversations = app.state.services.db.list_conversations(client_id)
        return {"conversations": conversations}

    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str, client_id: str = Depends(get_client_id)) -> dict:
        conversation = app.state.services.db.get_conversation(client_id, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return conversation

    @app.patch("/api/conversations/{conversation_id}")
    async def update_conversation(
        conversation_id: str,
        payload: ConversationUpdate,
        client_id: str = Depends(get_client_id),
    ) -> dict:
        conversation = app.state.services.db.update_conversation_title(
            client_id, conversation_id, payload.title
        )
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return conversation

    @app.delete("/api/conversations/{conversation_id}")
    async def delete_conversation(conversation_id: str, client_id: str = Depends(get_client_id)) -> dict:
        deleted = app.state.services.db.delete_conversation(client_id, conversation_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return {"ok": True}

    async def _iter_agent(svc: Services, client_id: str, payload: ChatRequest):
        queue: asyncio.Queue[dict | None] = asyncio.Queue()

        async def emit(event: dict) -> None:
            await queue.put(event)

        async def runner() -> None:
            try:
                await svc.agent.run_chat(client_id, payload, emit)
            except Exception as exc:
                await queue.put({"__exception__": exc})
            finally:
                await queue.put(None)

        task = asyncio.create_task(runner())
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                if "__exception__" in event:
                    raise event["__exception__"]
                yield event
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

    @app.post("/api/chat")
    async def chat(payload: ChatRequest, client_id: str = Depends(get_client_id)) -> StreamingResponse:
        svc = app.state.services
        _check_limit(svc, client_id, "chat", svc.settings.rate_limit_chat_per_minute)

        async def event_stream():
            try:
                async for event in _iter_agent(svc, client_id, payload):
                    yield _sse(event)
            except asyncio.CancelledError:
                raise
            except ConversationNotFound as exc:
                yield _sse({"type": "error", "code": "conversation_not_found", "message": str(exc)})
            except Exception as exc:
                from .llm import LLMError

                logger.exception("Chat stream failed")
                if isinstance(exc, LLMError):
                    message = (
                        "The local model server is not responding. Make sure llama-server is running, then try again."
                    )
                elif isinstance(exc, ValueError):
                    message = str(exc)
                else:
                    message = "Something went wrong while generating the answer. Please try again."
                yield _sse({"type": "error", "message": message})

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/documents")
    async def list_documents(client_id: str = Depends(get_client_id)) -> dict:
        return {"documents": app.state.services.db.list_documents(client_id)}

    @app.post("/api/documents", status_code=201)
    async def upload_document(
        file: UploadFile = File(...),
        client_id: str = Depends(get_client_id),
    ) -> dict:
        svc = app.state.services
        _check_limit(svc, client_id, "upload", svc.settings.rate_limit_upload_per_minute)
        filename = safe_filename(file.filename)
        data = await file.read(svc.settings.max_upload_bytes + 1)
        if not data:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")
        if len(data) > svc.settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail="File is too large (limit 20 MB).")
        content_type = guess_mime_type(filename, file.content_type)
        try:
            pages = await asyncio.to_thread(extract_pages, filename, file.content_type, data)
            document = await asyncio.to_thread(
                svc.rag.index_document,
                client_id,
                filename=filename,
                mime_type=content_type,
                size_bytes=len(data),
                pages=pages,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Document indexing failed")
            raise HTTPException(
                status_code=503,
                detail="Could not process the document right now. Check that the embedding model is available.",
            ) from exc
        return document

    @app.delete("/api/documents/{document_id}")
    async def delete_document(document_id: str, client_id: str = Depends(get_client_id)) -> dict:
        deleted = app.state.services.db.delete_document(client_id, document_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Document not found.")
        return {"ok": True}

    @app.post("/api/images/generate")
    async def generate_image(
        payload: ImageGenerateRequest,
        client_id: str = Depends(get_client_id),
    ) -> dict:
        svc = app.state.services
        _check_limit(svc, client_id, "image", svc.settings.rate_limit_image_per_minute)
        try:
            prompt = validate_image_prompt(payload.prompt)
        except SafetyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        db = svc.db
        if payload.conversation_id:
            conversation = db.get_conversation(client_id, payload.conversation_id, include_messages=False)
            if not conversation:
                raise HTTPException(status_code=404, detail="Conversation not found.")
        else:
            conversation = db.create_conversation(client_id, make_title(prompt))
        db.add_message(conversation["id"], "user", prompt)

        try:
            generated = await svc.image_service.generate(
                prompt,
                aspect_ratio=payload.aspect_ratio,
                steps=payload.steps,
            )
        except ImageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Image generation failed")
            raise HTTPException(status_code=502, detail=f"Image generation failed: {exc}") from exc

        image = store_image(svc.settings, db, client_id, prompt, generated)
        assistant = db.add_message(conversation["id"], "assistant", "", images=[image])
        return {
            "conversation_id": conversation["id"],
            "message_id": assistant["id"],
            "title": conversation["title"],
            "image": image,
        }

    @app.get("/api/images/{image_id}")
    async def get_image(image_id: str) -> FileResponse:
        svc = app.state.services
        image = svc.db.get_image(image_id)
        if not image:
            raise HTTPException(status_code=404, detail="Image not found.")
        path = svc.settings.images_dir / image["filename"]
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Image file not found.")
        return FileResponse(
            path,
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=86400"},
        )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
