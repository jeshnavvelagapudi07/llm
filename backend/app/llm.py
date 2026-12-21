from __future__ import annotations

import json
from typing import AsyncIterator

import httpx

from .config import Settings


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = (base_url or settings.llm_base_url).rstrip("/")
        self.model = model or settings.llm_model
        self.api_key = api_key if api_key is not None else settings.llm_api_key
        self.timeout = settings.llm_timeout_seconds
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout, connect=10.0, write=30.0),
            transport=self.transport,
            trust_env=False,
        )

    async def health(self) -> tuple[bool, list[str]]:
        try:
            async with self._client() as client:
                response = await client.get(f"{self.base_url}/models", headers=self._headers(), timeout=2.5)
                if response.status_code >= 400:
                    return False, []
                payload = response.json()
                models = [item.get("id", "") for item in payload.get("data", []) if item.get("id")]
                return True, models
        except Exception:
            return False, []

    async def stream_chat(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[dict]:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": temperature if temperature is not None else 0.6,
            "max_tokens": max_tokens or 1400,
            "top_p": 0.9,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        url = f"{self.base_url}/chat/completions"
        tool_calls: dict[int, dict] = {}
        finish_reason: str | None = None
        usage: dict | None = None

        try:
            async with self._client() as client:
                async with client.stream("POST", url, json=payload, headers=self._headers()) as response:
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", errors="replace")[:500]
                        raise LLMError(f"Model server returned {response.status_code}: {body}")

                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield {"type": "delta", "content": content}
                        for item in delta.get("tool_calls") or []:
                            index = int(item.get("index", 0))
                            slot = tool_calls.setdefault(
                                index,
                                {"id": item.get("id") or f"call_{index}", "name": "", "arguments": ""},
                            )
                            if item.get("id"):
                                slot["id"] = item["id"]
                            function = item.get("function") or {}
                            if function.get("name"):
                                slot["name"] += function["name"]
                            if function.get("arguments"):
                                slot["arguments"] += function["arguments"]
                        if choice.get("finish_reason"):
                            finish_reason = choice["finish_reason"]
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach the local model server at {self.base_url}: {exc}") from exc

        if tool_calls:
            yield {
                "type": "tool_calls",
                "tool_calls": [tool_calls[index] for index in sorted(tool_calls)],
            }
        yield {"type": "done", "finish_reason": finish_reason, "usage": usage}
