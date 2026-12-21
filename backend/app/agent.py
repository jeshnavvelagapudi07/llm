from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Awaitable, Callable

from .config import Settings
from .db import Database
from .images import ASPECT_DIMENSIONS, ImageService, store_image
from .llm import LLMClient, LLMError
from .prompts import render_system_prompt
from .rag import RAGService, RetrievedChunk
from .safety import SafetyError, current_time_answer, now_context, validate_image_prompt
from .schemas import ChatRequest
from .web_search import WebResult, WebSearchService

logger = logging.getLogger("ruri.agent")

Emit = Callable[[dict], Awaitable[None]]


class ConversationNotFound(LookupError):
    pass


SEARCH_DOCUMENTS_TOOL = {
    "type": "function",
    "function": {
        "name": "search_documents",
        "description": "Search the passages from files the user uploaded. Use for questions about the user's documents or PDFs.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Search query in the user's language."}},
            "required": ["query"],
        },
    },
}

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Search the public web and read top pages. Use for current events, recent facts, prices, schedules, or anything you cannot verify from your own knowledge.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "A focused web search query."}},
            "required": ["query"],
        },
    },
}

GENERATE_IMAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "generate_image",
        "description": "Generate an original image from a text prompt and show it to the user. Use whenever the user asks to draw, create, or generate a picture, image, or illustration.",
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Detailed visual description in English."},
                "aspect_ratio": {
                    "type": "string",
                    "enum": list(ASPECT_DIMENSIONS.keys()),
                    "description": "Image aspect ratio. Default 1:1.",
                },
            },
            "required": ["prompt"],
        },
    },
}

GET_CURRENT_TIME_TOOL = {
    "type": "function",
    "function": {
        "name": "get_current_time",
        "description": "Get the current date and time in a timezone, for example Asia/Tokyo or UTC.",
        "parameters": {
            "type": "object",
            "properties": {"timezone": {"type": "string", "description": "IANA timezone name or common abbreviation."}},
            "required": ["timezone"],
        },
    },
}


def build_tools(*, has_documents: bool, web_mode: str) -> list[dict]:
    tools: list[dict] = []
    if has_documents:
        tools.append(SEARCH_DOCUMENTS_TOOL)
    if web_mode != "off":
        tools.append(WEB_SEARCH_TOOL)
    tools.append(GENERATE_IMAGE_TOOL)
    tools.append(GET_CURRENT_TIME_TOOL)
    return tools


def make_title(text: str) -> str:
    flat = " ".join(text.split()).strip()
    if not flat:
        return "New chat"
    return flat[:60] + ("…" if len(flat) > 60 else "")


def _page_suffix(page: int | None) -> str:
    return f", p. {page}" if page else ""


class SourceCollector:
    def __init__(self) -> None:
        self.sources: list[dict] = []
        self._doc_ids: dict[str, str] = {}
        self._web_ids: dict[str, str] = {}
        self._doc_count = 0
        self._web_count = 0

    def add_doc(self, hit: RetrievedChunk) -> tuple[str, dict | None]:
        if hit.id in self._doc_ids:
            return self._doc_ids[hit.id], None
        self._doc_count += 1
        source_id = f"S{self._doc_count}"
        self._doc_ids[hit.id] = source_id
        source = {
            "id": source_id,
            "kind": "document",
            "title": hit.filename,
            "page": hit.page,
            "url": None,
            "snippet": hit.content[:260],
        }
        self.sources.append(source)
        return source_id, source

    def add_web(self, result: WebResult) -> tuple[str, dict | None]:
        if result.url in self._web_ids:
            return self._web_ids[result.url], None
        self._web_count += 1
        source_id = f"W{self._web_count}"
        self._web_ids[result.url] = source_id
        source = {
            "id": source_id,
            "kind": "web",
            "title": result.title,
            "page": None,
            "url": result.url,
            "snippet": (result.snippet or result.content)[:260],
        }
        self.sources.append(source)
        return source_id, source


def _safe_input(args: dict) -> dict:
    clean: dict = {}
    for key, value in args.items():
        if isinstance(value, str):
            clean[key] = value[:400]
        elif isinstance(value, (int, float, bool)) or value is None:
            clean[key] = value
    return clean


class AgentService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        llm: LLMClient,
        rag: RAGService,
        web_search: WebSearchService,
        image_service: ImageService,
    ):
        self.db = db
        self.settings = settings
        self.llm = llm
        self.rag = rag
        self.web_search = web_search
        self.image_service = image_service

    def _build_history(self, conversation_id: str) -> list[dict]:
        rows = self.db.get_recent_history(conversation_id, self.settings.max_context_messages)
        selected: list[dict] = []
        budget = self.settings.history_char_budget
        for row in reversed(rows):
            if row["role"] not in ("user", "assistant"):
                continue
            content = row["content"].strip()
            if not content:
                continue
            if len(content) > 2500:
                content = content[:2500] + "…"
            if selected and len(content) > budget:
                break
            selected.append({"role": row["role"], "content": content})
            budget -= len(content)
        selected.reverse()
        return selected

    async def _web_blocks(
        self,
        query: str,
        language: str,
        collector: SourceCollector,
    ) -> tuple[list[str], list[dict], list[WebResult]]:
        results = await self.web_search.search(query, language=language)
        blocks: list[str] = []
        new_sources: list[dict] = []
        for result in results:
            source_id, source = collector.add_web(result)
            if source:
                new_sources.append(source)
            text = (result.content or result.snippet or "").strip()[:1500]
            blocks.append(f"[{source_id}] {result.title}\nURL: {result.url}\n{text}")
        return blocks, new_sources, results

    async def run_chat(self, client_id: str, request: ChatRequest, emit: Emit) -> None:
        started = time.monotonic()
        message = request.message.strip()
        if not message:
            raise ValueError("Message is empty.")
        if len(message) > self.settings.max_message_chars:
            raise ValueError(f"Message is too long (limit {self.settings.max_message_chars} characters).")

        preferences = self.db.get_preferences(client_id)
        language = request.language or str(preferences.get("language") or "auto")
        if language not in ("auto", "en", "ja"):
            language = "auto"
        web_mode = request.web_search or str(preferences.get("web_search") or "auto")
        if web_mode not in ("auto", "on", "off"):
            web_mode = "auto"
        persona = request.persona or str(preferences.get("persona") or "default")

        if request.conversation_id:
            conversation = self.db.get_conversation(client_id, request.conversation_id, include_messages=False)
            if not conversation:
                raise ConversationNotFound("Conversation not found.")
        else:
            conversation = self.db.create_conversation(client_id, make_title(message))

        conversation_id = conversation["id"]
        user_message = self.db.add_message(conversation_id, "user", message)
        await emit(
            {
                "type": "meta",
                "conversation_id": conversation_id,
                "user_message_id": user_message["id"],
                "title": conversation["title"],
            }
        )

        collector = SourceCollector()
        doc_blocks: list[str] = []
        web_blocks: list[str] = []
        has_documents = self.rag.has_documents(client_id)

        if has_documents:
            try:
                hits = await asyncio.to_thread(
                    self.rag.search,
                    client_id,
                    message,
                    top_k=self.settings.rag_top_k,
                )
            except Exception:
                logger.exception("Document retrieval failed")
                hits = []
            new_sources: list[dict] = []
            for hit in hits:
                source_id, source = collector.add_doc(hit)
                if source:
                    new_sources.append(source)
                doc_blocks.append(f"[{source_id}] ({hit.filename}{_page_suffix(hit.page)})\n{hit.content}")
            if new_sources:
                await emit({"type": "sources", "sources": new_sources})

        if web_mode == "on":
            prepass_id = "prepass_web"
            await emit(
                {
                    "type": "tool",
                    "id": prepass_id,
                    "name": "web_search",
                    "status": "running",
                    "input": {"query": message},
                }
            )
            try:
                web_blocks, new_sources, results = await self._web_blocks(message, language, collector)
                if new_sources:
                    await emit({"type": "sources", "sources": new_sources})
                await emit(
                    {
                        "type": "tool",
                        "id": prepass_id,
                        "name": "web_search",
                        "status": "done",
                        "summary": f"{len(results)} results",
                        "input": {"query": message},
                    }
                )
            except Exception as exc:
                logger.warning("Web prepass failed: %s", exc)
                await emit(
                    {
                        "type": "tool",
                        "id": prepass_id,
                        "name": "web_search",
                        "status": "error",
                        "summary": "Web search unavailable",
                        "input": {"query": message},
                    }
                )

        context_parts: list[str] = []
        if doc_blocks:
            context_parts.append(
                "<document_context>\n"
                + "\n\n".join(doc_blocks)
                + "\n</document_context>"
            )
        if web_blocks:
            context_parts.append(
                "<web_context>\n"
                + "\n\n".join(web_blocks)
                + "\n</web_context>"
            )
        context_block = "\n\n".join(context_parts)

        current_datetime, jst_datetime, _ = now_context()
        system_prompt = render_system_prompt(
            language=language,
            current_datetime=current_datetime,
            jst_datetime=jst_datetime,
            web_mode=web_mode,
            persona=persona,
            custom_instructions=str(preferences.get("custom_instructions") or ""),
            context_block=context_block,
            user_message=message,
        )

        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        messages.extend(self._build_history(conversation_id))
        tools = build_tools(has_documents=has_documents, web_mode=web_mode)

        answer_chunks: list[str] = []
        tool_trace: list[dict] = []
        images: list[dict] = []
        last_usage: dict | None = None
        finished = False

        for _step in range(max(1, self.settings.agent_max_steps)):
            segment_text = ""
            tool_calls: list[dict] = []
            async for event in self.llm.stream_chat(
                messages,
                tools=tools,
                temperature=self.settings.llm_temperature,
                max_tokens=self.settings.llm_max_output_tokens,
            ):
                event_type = event.get("type")
                if event_type == "delta":
                    delta = event.get("content") or ""
                    segment_text += delta
                    answer_chunks.append(delta)
                    await emit({"type": "token", "delta": delta})
                elif event_type == "tool_calls":
                    tool_calls = event.get("tool_calls") or []
                elif event_type == "done":
                    if event.get("usage"):
                        last_usage = event["usage"]

            if not tool_calls:
                finished = True
                break

            openai_calls = []
            for index, call in enumerate(tool_calls):
                call_id = call.get("id") or f"call_{index}"
                call["id"] = call_id
                openai_calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": call.get("name") or "",
                            "arguments": call.get("arguments") or "{}",
                        },
                    }
                )
            messages.append(
                {
                    "role": "assistant",
                    "content": segment_text or None,
                    "tool_calls": openai_calls,
                }
            )

            for call in tool_calls:
                call_id = call["id"]
                name = (call.get("name") or "").strip()
                raw_args = call.get("arguments") or "{}"
                args: dict = {}
                parse_error: str | None = None
                try:
                    parsed = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    if not isinstance(parsed, dict):
                        raise ValueError("Arguments must be a JSON object.")
                    args = parsed
                except Exception as exc:
                    parse_error = str(exc)

                safe_args = _safe_input(args)
                await emit(
                    {
                        "type": "tool",
                        "id": call_id,
                        "name": name,
                        "status": "running",
                        "input": safe_args,
                    }
                )

                status = "done"
                summary = ""
                try:
                    if parse_error:
                        raise ValueError(f"Invalid tool arguments: {parse_error}")
                    if name == "search_documents":
                        query = str(args.get("query") or message).strip()
                        if not has_documents:
                            result = "The user has not uploaded any documents."
                            summary = "No documents"
                        else:
                            hits = await asyncio.to_thread(
                                self.rag.search,
                                client_id,
                                query,
                                top_k=max(self.settings.rag_top_k, 5),
                            )
                            new_sources = []
                            blocks = []
                            for hit in hits:
                                source_id, source = collector.add_doc(hit)
                                if source:
                                    new_sources.append(source)
                                blocks.append(
                                    f"[{source_id}] ({hit.filename}{_page_suffix(hit.page)})\n{hit.content}"
                                )
                            if new_sources:
                                await emit({"type": "sources", "sources": new_sources})
                            if hits:
                                result = "\n\n".join(blocks)
                                summary = f"{len(hits)} passages"
                            else:
                                result = "No relevant passages were found in the uploaded documents."
                                summary = "No matches"
                    elif name == "web_search":
                        if web_mode == "off":
                            result = "Web search is disabled for this turn."
                            summary = "Disabled"
                        else:
                            query = str(args.get("query") or message).strip()
                            new_blocks, new_sources, results = await self._web_blocks(
                                query, language, collector
                            )
                            if new_sources:
                                await emit({"type": "sources", "sources": new_sources})
                            result = "\n\n".join(new_blocks) if new_blocks else "No web results were found."
                            summary = f"{len(results)} results"
                    elif name == "generate_image":
                        prompt = validate_image_prompt(str(args.get("prompt") or ""))
                        aspect = str(args.get("aspect_ratio") or "1:1")
                        if aspect not in ASPECT_DIMENSIONS:
                            aspect = "1:1"
                        generated = await self.image_service.generate(prompt, aspect_ratio=aspect)
                        image = store_image(self.settings, self.db, client_id, prompt, generated)
                        images.append(image)
                        await emit({"type": "image", "image": image})
                        result = json.dumps(
                            {
                                "status": "ok",
                                "image_id": image["id"],
                                "url": image["url"],
                                "width": image["width"],
                                "height": image["height"],
                                "prompt": prompt,
                                "note": "The image has been shown to the user. Briefly describe what you made.",
                            },
                            ensure_ascii=False,
                        )
                        summary = "Image generated"
                    elif name == "get_current_time":
                        result = current_time_answer(str(args.get("timezone") or "UTC"))
                        summary = result
                    else:
                        result = f"Unknown tool: {name}"
                        summary = "Unknown tool"
                except SafetyError as exc:
                    status = "error"
                    summary = str(exc)
                    result = f"Tool error: {exc}"
                except Exception as exc:
                    status = "error"
                    summary = "Failed"
                    result = f"Tool error: {exc}"
                    logger.exception("Tool %s failed", name)

                trace_entry = {
                    "id": call_id,
                    "name": name,
                    "status": status,
                    "summary": summary,
                    "input": safe_args,
                }
                tool_trace.append(trace_entry)
                await emit(
                    {
                        "type": "tool",
                        "id": call_id,
                        "name": name,
                        "status": status,
                        "summary": summary,
                        "input": safe_args,
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": name,
                        "content": result[:12000],
                    }
                )

        if not finished:
            messages.append(
                {
                    "role": "system",
                    "content": "You have reached the tool step limit. Answer the user now using the information already gathered. Do not call any more tools.",
                }
            )
            async for event in self.llm.stream_chat(
                messages,
                tools=None,
                temperature=self.settings.llm_temperature,
                max_tokens=self.settings.llm_max_output_tokens,
            ):
                if event.get("type") == "delta":
                    delta = event.get("content") or ""
                    answer_chunks.append(delta)
                    await emit({"type": "token", "delta": delta})
                elif event.get("type") == "done" and event.get("usage"):
                    last_usage = event["usage"]

        answer = "".join(answer_chunks).strip()
        if not answer and not images:
            raise LLMError("The local model returned an empty answer.")

        saved = self.db.add_message(
            conversation_id,
            "assistant",
            answer,
            sources=collector.sources,
            tools=tool_trace,
            images=images,
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "chat_completed client=%s conversation=%s model=%s latency_ms=%s tools=%s sources=%s images=%s usage=%s",
            client_id,
            conversation_id,
            self.llm.model,
            latency_ms,
            [entry["name"] for entry in tool_trace],
            len(collector.sources),
            len(images),
            last_usage,
        )
        await emit(
            {
                "type": "done",
                "conversation_id": conversation_id,
                "message_id": saved["id"],
                "title": conversation["title"],
                "sources": collector.sources,
                "tools": tool_trace,
                "images": images,
                "usage": last_usage,
                "latency_ms": latency_ms,
            }
        )
