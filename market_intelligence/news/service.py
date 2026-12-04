"""Crypto news intelligence tools."""

from __future__ import annotations

from typing import List, Optional, Sequence

from ..base import BaseService, parse_duration
from ..cache.manager import make_cache_key
from ..errors import ProviderError
from ..schemas import ToolResponse
from .models import NewsListData
from .provider import NewsProvider

MAX_NEWS_LIMIT = 50


class NewsService(BaseService):
    tool_name = "get_recent_crypto_news"

    def __init__(self, settings, http, cache, provider: NewsProvider) -> None:
        super().__init__(settings, http, cache)
        self.provider = provider

    async def get_recent_crypto_news(
        self,
        *,
        token: Optional[str] = None,
        time_range: str = "24h",
        limit: int = 20,
        event_types: Optional[Sequence[str]] = None,
    ) -> ToolResponse[NewsListData]:
        token = token.strip().upper() if token else None
        try:
            parse_duration(time_range)
        except ValueError as exc:
            return self._error(
                token=token,
                source=self.provider.name,
                message=str(exc),
                code="invalid_arguments",
            )

        if limit < 1 or limit > MAX_NEWS_LIMIT:
            return self._error(
                token=token,
                source=self.provider.name,
                message=f"limit must be between 1 and {MAX_NEWS_LIMIT}",
                code="invalid_arguments",
            )

        event_types_key = sorted({item.lower() for item in (event_types or [])})
        cache_key = make_cache_key(
            "news",
            self.provider.name,
            token or "all",
            time_range,
            limit,
            event_types_key,
        )

        try:
            cached = await self.cache.get_or_create(
                cache_key,
                self.settings.cache_ttl_news_seconds,
                lambda: self.provider.list_news(
                    token=token,
                    time_range=time_range,
                    limit=limit,
                    event_types=event_types,
                ),
            )
        except ProviderError as exc:
            return self._from_provider_error(
                exc, token=token, source=self.provider.name
            )
        except Exception as exc:  # defensive: never leak provider internals
            return self._error(
                token=token,
                source=self.provider.name,
                message=f"news provider failed: {exc}",
                code="provider_error",
            )

        result = cached.value
        data = NewsListData(
            items=result.items,
            count=len(result.items),
            requested_limit=limit,
            time_range=time_range,
            deduplicated_count=result.deduplicated_count,
        )

        return self._success(
            data,
            token=token,
            source=result.source,
            data_timestamp=result.data_timestamp,
            extra={
                "cache_hit": cached.cache_hit,
                "cache_age_seconds": cached.age_seconds,
                "raw_count": result.raw_count,
                "deduplicated_count": result.deduplicated_count,
                "time_range": time_range,
                "requested_limit": limit,
            },
        )

    async def get_news_details(self, *, news_id: str) -> ToolResponse:
        tool_name = "get_news_details"
        cache_key = make_cache_key("news_detail", self.provider.name, news_id)

        try:
            cached = await self.cache.get_or_create(
                cache_key,
                self.settings.cache_ttl_news_seconds,
                lambda: self.provider.get_news(news_id),
            )
        except ProviderError as exc:
            return self._as_tool(
                self._from_provider_error(exc, token=None, source=self.provider.name),
                tool_name,
            )
        except Exception as exc:
            return self._as_tool(
                self._error(
                    token=None,
                    source=self.provider.name,
                    message=f"news provider failed: {exc}",
                    code="provider_error",
                ),
                tool_name,
            )

        details = cached.value
        if details is None:
            return self._as_tool(
                self._unavailable(
                    token=None,
                    source=self.provider.name,
                    message=f"news {news_id!r} was not found",
                    code="news_not_found",
                    extra={"cache_hit": cached.cache_hit},
                ),
                tool_name,
            )

        return self._as_tool(
            self._success(
                details,
                token=None,
                source=self.provider.name,
                data_timestamp=details.published_at,
                extra={
                    "cache_hit": cached.cache_hit,
                    "cache_age_seconds": cached.age_seconds,
                    "news_id": details.news_id,
                },
            ),
            tool_name,
        )

    @staticmethod
    def _as_tool(response: ToolResponse, tool_name: str) -> ToolResponse:
        response.tool = tool_name
        return response
