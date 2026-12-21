from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlparse

import httpx
import trafilatura
from bs4 import BeautifulSoup

from .config import Settings
from .safety import detect_language


class WebSearchError(RuntimeError):
    pass


class UnsafeURLError(WebSearchError):
    pass


@dataclass
class WebResult:
    title: str
    url: str
    snippet: str
    content: str
    source: str


class WebSearchService:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        allow_private: bool | None = None,
    ):
        self.settings = settings
        self.transport = transport
        self.allow_private = settings.web_fetch_allow_private if allow_private is None else allow_private
        self.user_agent = "Ruri/1.0 (self-hosted assistant; +https://github.com/jeshnavvelagapudi07/llm)"

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=min(5.0, timeout)),
            follow_redirects=False,
            headers={"User-Agent": self.user_agent},
            transport=self.transport,
        )

    async def _ensure_safe_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise UnsafeURLError(f"Unsupported URL: {url}")
        if self.allow_private:
            return
        host = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        loop = asyncio.get_running_loop()
        try:
            infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise UnsafeURLError(f"Could not resolve host: {host}") from exc
        if not infos:
            raise UnsafeURLError(f"Could not resolve host: {host}")
        for info in infos:
            address = ipaddress.ip_address(info[4][0])
            if not address.is_global:
                raise UnsafeURLError("Refusing to fetch a private or local network address.")

    async def _fetch_page(self, url: str) -> str:
        current = url
        async with self._client(self.settings.web_fetch_timeout_seconds) as client:
            for _ in range(4):
                await self._ensure_safe_url(current)
                async with client.stream("GET", current) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            return ""
                        current = urljoin(current, location)
                        continue
                    if response.status_code >= 400:
                        return ""
                    content_type = response.headers.get("content-type", "").lower()
                    if "text/html" not in content_type and "text/plain" not in content_type:
                        return ""
                    chunks: list[bytes] = []
                    size = 0
                    async for part in response.aiter_bytes():
                        chunks.append(part)
                        size += len(part)
                        if size >= self.settings.web_fetch_max_bytes:
                            break
                    raw = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
                    if "text/plain" in content_type:
                        return raw.strip()[:5000]
                    return self._extract_main_text(raw)
        return ""

    @staticmethod
    def _extract_main_text(html: str) -> str:
        try:
            extracted = trafilatura.extract(
                html,
                include_comments=False,
                include_tables=True,
                favor_recall=True,
            )
            if extracted:
                return extracted.strip()[:5000]
        except Exception:
            pass
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"]):
            tag.decompose()
        text = soup.get_text(" ", strip=True)
        return " ".join(text.split())[:5000]

    async def _searxng(self, query: str, language: str) -> list[WebResult]:
        base = (self.settings.searxng_url or "").rstrip("/")
        if not base:
            return []
        params = {
            "q": query,
            "format": "json",
            "language": "ja" if language == "ja" else "en",
            "safesearch": "1",
        }
        async with self._client(self.settings.web_search_timeout_seconds) as client:
            response = await client.get(f"{base}/search", params=params)
            response.raise_for_status()
            payload = response.json()
        results: list[WebResult] = []
        for item in (payload.get("results") or [])[: self.settings.web_max_results]:
            url = item.get("url")
            if not url:
                continue
            results.append(
                WebResult(
                    title=(item.get("title") or url).strip(),
                    url=url,
                    snippet=(item.get("content") or "").strip()[:500],
                    content="",
                    source="searxng",
                )
            )
        return results

    async def _wikipedia(self, query: str, language: str) -> list[WebResult]:
        lang = "ja" if language == "ja" else "en"
        api = f"https://{lang}.wikipedia.org/w/api.php"
        headers = {"Accept": "application/json"}
        async with self._client(self.settings.web_search_timeout_seconds) as client:
            search_response = await client.get(
                api,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": self.settings.web_max_results,
                    "format": "json",
                    "utf8": 1,
                },
                headers=headers,
            )
            search_response.raise_for_status()
            hits = ((search_response.json().get("query") or {}).get("search") or [])[: self.settings.web_max_results]
            if not hits:
                return []
            titles = "|".join(hit["title"] for hit in hits)
            extract_response = await client.get(
                api,
                params={
                    "action": "query",
                    "prop": "extracts",
                    "explaintext": 1,
                    "exintro": 1,
                    "titles": titles,
                    "format": "json",
                    "utf8": 1,
                },
                headers=headers,
            )
            extract_response.raise_for_status()
            pages = (extract_response.json().get("query") or {}).get("pages") or {}

        extracts = {page.get("title", ""): (page.get("extract") or "").strip() for page in pages.values()}
        results: list[WebResult] = []
        for hit in hits:
            title = hit.get("title", "")
            snippet = BeautifulSoup(hit.get("snippet", ""), "html.parser").get_text(" ", strip=True)
            content = extracts.get(title, "")
            results.append(
                WebResult(
                    title=title,
                    url=f"https://{lang}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
                    snippet=snippet[:500],
                    content=content[:5000],
                    source="wikipedia",
                )
            )
        return results

    async def search(self, query: str, language: str = "auto") -> list[WebResult]:
        query = query.strip()
        if not query:
            raise WebSearchError("Search query is empty.")
        resolved_language = detect_language(query) if language == "auto" else language
        errors: list[str] = []

        results: list[WebResult] = []
        if self.settings.searxng_url:
            try:
                results = await self._searxng(query, resolved_language)
            except Exception as exc:
                errors.append(f"SearXNG: {exc}")
        if not results:
            try:
                results = await self._wikipedia(query, resolved_language)
            except Exception as exc:
                errors.append(f"Wikipedia: {exc}")

        if not results:
            detail = "; ".join(errors) if errors else "no results"
            raise WebSearchError(f"Web search failed ({detail}).")

        results = results[: self.settings.web_max_results]
        pages_to_fetch = [result for result in results[: self.settings.web_fetch_pages] if not result.content]

        async def fetch(result: WebResult) -> None:
            try:
                text = await self._fetch_page(result.url)
                if text:
                    result.content = text[:5000]
            except Exception:
                return

        if pages_to_fetch:
            await asyncio.gather(*(fetch(result) for result in pages_to_fetch))

        for result in results:
            if not result.content:
                result.content = result.snippet
        return results
