import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
_SECRET_PATTERN = re.compile(
    r"(tvly-[A-Za-z0-9_-]+|gsk_[A-Za-z0-9_-]+|Bearer\s+[A-Za-z0-9._-]+)"
)
_QUOTA_TERMS = (
    "quota",
    "plan",
    "credit",
    "limit exceeded",
    "usage limit",
    "pay-as-you-go",
    "billing",
    "upgrade",
)


def _sanitize_text(text: str) -> str:
    return _SECRET_PATTERN.sub("[REDACTED]", text).strip()[:300]


@dataclass(frozen=True)
class SearchResultItem:
    title: str
    url: str
    snippet: str
    score: float | None = None


@dataclass(frozen=True)
class SearchResponse:
    query: str
    available: bool
    results: list[SearchResultItem] = field(default_factory=list)
    unavailable_reason: str | None = None
    error_code: str | None = None
    quota_exhausted: bool = False
    stop_for_workflow: bool = False


class WebSearchService(Protocol):
    def check_availability(self) -> tuple[bool, str | None, str | None]: ...

    async def search(self, query: str) -> SearchResponse: ...

    async def close(self) -> None: ...


class TavilySearchService:
    """Tavily Search API client using basic search depth and strict free-tier guards."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def check_availability(self) -> tuple[bool, str | None, str | None]:
        if not self.settings.web_search_enabled:
            return (
                False,
                "SEARCH_DISABLED",
                "Web search is disabled (WEB_SEARCH_ENABLED=false).",
            )
        if self.settings.web_search_provider.lower() != "tavily":
            return (
                False,
                "SEARCH_PROVIDER_UNSUPPORTED",
                "Configured web search provider is not supported.",
            )
        if not self.settings.tavily_api_key:
            return (
                False,
                "SEARCH_UNCONFIGURED",
                "Tavily API key is not configured.",
            )
        return (True, None, None)

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            client_kwargs: dict[str, Any] = {
                "timeout": self.settings.web_search_timeout_seconds,
            }
            if self._transport is not None:
                client_kwargs["transport"] = self._transport
            self._client = httpx.AsyncClient(**client_kwargs)
        return self._client

    async def search(self, query: str) -> SearchResponse:
        available, error_code, reason = self.check_availability()
        if not available:
            return SearchResponse(
                query=query,
                available=False,
                results=[],
                unavailable_reason=reason,
                error_code=error_code,
                stop_for_workflow=True,
            )

        clean_query = query.strip()
        if not clean_query:
            return SearchResponse(query=query, available=True, results=[])

        payload = {
            "query": clean_query,
            "search_depth": "basic",
            "max_results": self.settings.web_search_max_results,
            "include_answer": False,
            "include_images": False,
            "include_raw_content": False,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.settings.tavily_api_key}",
        }

        client = self._get_client()
        max_attempts = 2  # initial attempt + at most 1 retry on temporary network/5xx error

        for attempt in range(max_attempts):
            try:
                response = await client.post(
                    TAVILY_SEARCH_URL,
                    json=payload,
                    headers=headers,
                )
            except httpx.TimeoutException:
                if attempt + 1 < max_attempts:
                    continue
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason="Web search timed out.",
                    error_code="SEARCH_TIMEOUT",
                )
            except httpx.RequestError:
                if attempt + 1 < max_attempts:
                    continue
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason="Web search network request failed.",
                    error_code="SEARCH_NETWORK_ERROR",
                )

            status = response.status_code
            if status in (500, 502, 503, 504):
                if attempt + 1 < max_attempts:
                    continue
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason=f"Web search provider unavailable (HTTP {status}).",
                    error_code=f"SEARCH_SERVER_ERROR_{status}",
                )

            if status in (401, 403):
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason="Web search authentication failed.",
                    error_code="SEARCH_AUTH_ERROR",
                    stop_for_workflow=True,
                )

            if status in (402, 432, 433):
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason=(
                        "Tavily free quota or plan limit exhausted; "
                        "web research is unavailable."
                    ),
                    error_code="SEARCH_QUOTA_EXHAUSTED",
                    quota_exhausted=True,
                    stop_for_workflow=True,
                )

            if status == 429:
                body_text = _sanitize_text(response.text).lower()
                is_quota = any(term in body_text for term in _QUOTA_TERMS)
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason=(
                        "Tavily free quota or rate limit reached; "
                        "web research is unavailable."
                    ),
                    error_code=(
                        "SEARCH_QUOTA_EXHAUSTED"
                        if is_quota
                        else "SEARCH_RATE_LIMITED"
                    ),
                    quota_exhausted=is_quota,
                    stop_for_workflow=True,
                )

            if status >= 400:
                return SearchResponse(
                    query=clean_query,
                    available=False,
                    unavailable_reason=(
                        f"Web search rejected by provider (HTTP {status})."
                    ),
                    error_code=f"SEARCH_CLIENT_ERROR_{status}",
                )

            return self._parse_success_response(clean_query, response)

        return SearchResponse(
            query=clean_query,
            available=False,
            unavailable_reason="Web search failed after retry.",
            error_code="SEARCH_FAILED",
        )

    def _parse_success_response(
        self, query: str, response: httpx.Response
    ) -> SearchResponse:
        try:
            data = response.json()
        except ValueError:
            return SearchResponse(
                query=query,
                available=False,
                unavailable_reason="Web search returned malformed JSON.",
                error_code="SEARCH_MALFORMED_RESPONSE",
            )

        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            return SearchResponse(
                query=query,
                available=False,
                unavailable_reason="Web search returned an unexpected payload.",
                error_code="SEARCH_MALFORMED_RESPONSE",
            )

        items: list[SearchResultItem] = []
        for raw_item in data["results"]:
            if not isinstance(raw_item, dict):
                return SearchResponse(
                    query=query,
                    available=False,
                    unavailable_reason="Web search returned malformed result items.",
                    error_code="SEARCH_MALFORMED_RESPONSE",
                )
            title = raw_item.get("title")
            url = raw_item.get("url")
            content = raw_item.get("content")
            if (
                not isinstance(title, str)
                or not isinstance(url, str)
                or not isinstance(content, str)
                or not url.strip()
            ):
                return SearchResponse(
                    query=query,
                    available=False,
                    unavailable_reason="Web search result missing required fields.",
                    error_code="SEARCH_MALFORMED_RESPONSE",
                )
            raw_score = raw_item.get("score")
            score = float(raw_score) if isinstance(raw_score, (int, float)) else None
            items.append(
                SearchResultItem(
                    title=title.strip(),
                    url=url.strip(),
                    snippet=content.strip(),
                    score=score,
                )
            )

        return SearchResponse(
            query=query,
            available=True,
            results=items,
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
