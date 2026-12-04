"""Async HTTP client with timeouts, retries and rate-limit handling."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Awaitable, Callable, Dict, Optional

import httpx

from ..errors import ProviderError


async def _default_sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def _retry_after_seconds(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError):
        return None


class HttpClient:
    def __init__(
        self,
        *,
        timeout_seconds: float = 10.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        backoff_max_seconds: float = 8.0,
        user_agent: str = "NewsAlpha-MarketIntelligence/0.1",
        transport: Optional[httpx.AsyncBaseTransport] = None,
        sleep: Callable[[float], Awaitable[None]] = _default_sleep,
    ) -> None:
        self._max_retries = max(0, max_retries)
        self._backoff_base = max(0.0, backoff_base_seconds)
        self._backoff_max = max(0.0, backoff_max_seconds)
        self._sleep = sleep
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            follow_redirects=True,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "HttpClient":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    async def get_json(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        source: Optional[str] = None,
    ) -> Any:
        return await self._request_json(
            "GET", url, params=params, headers=headers, source=source
        )

    async def post_json(
        self,
        url: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        source: Optional[str] = None,
    ) -> Any:
        return await self._request_json(
            "POST", url, json_body=json_body, headers=headers, source=source
        )

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        source: Optional[str] = None,
    ) -> Any:
        last_error: Optional[ProviderError] = None

        for attempt in range(self._max_retries + 1):
            retry_after: Optional[float] = None
            try:
                response = await self._client.request(
                    method,
                    url,
                    params=params,
                    headers=headers,
                    json=json_body,
                )
            except httpx.TimeoutException as exc:
                last_error = ProviderError(
                    "timeout",
                    f"request timed out: {exc}",
                    retryable=True,
                    source=source,
                )
            except httpx.RequestError as exc:
                last_error = ProviderError(
                    "network_error",
                    f"request failed: {exc}",
                    retryable=True,
                    source=source,
                )
            else:
                status = response.status_code
                if status == 429:
                    last_error = ProviderError(
                        "rate_limited",
                        "provider rate limit hit",
                        retryable=True,
                        source=source,
                        status_code=status,
                    )
                    retry_after = _retry_after_seconds(response.headers.get("Retry-After"))
                elif 500 <= status < 600:
                    last_error = ProviderError(
                        "http_error",
                        f"provider returned HTTP {status}",
                        retryable=True,
                        source=source,
                        status_code=status,
                    )
                elif status >= 400:
                    raise ProviderError(
                        "http_error",
                        f"provider returned HTTP {status}",
                        retryable=False,
                        source=source,
                        status_code=status,
                    )
                else:
                    try:
                        return response.json()
                    except ValueError as exc:
                        raise ProviderError(
                            "invalid_json",
                            f"provider returned invalid JSON: {exc}",
                            retryable=False,
                            source=source,
                            status_code=status,
                        )

            if attempt >= self._max_retries:
                break

            delay = (
                retry_after
                if retry_after is not None
                else min(self._backoff_max, self._backoff_base * (2**attempt))
            )
            await self._sleep(max(0.0, delay))

        assert last_error is not None
        raise last_error
