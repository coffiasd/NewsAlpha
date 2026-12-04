from __future__ import annotations

import httpx
import pytest

from market_intelligence.errors import ProviderError
from market_intelligence.http.client import HttpClient


async def _noop_sleep(_: float) -> None:
    return None


@pytest.mark.asyncio
async def test_retry_on_5xx() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, json={"error": "unavailable"})
        return httpx.Response(200, json={"ok": True})

    client = HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=1,
        backoff_base_seconds=0,
        sleep=_noop_sleep,
    )
    assert await client.get_json("https://example.invalid") == {"ok": True}
    assert calls == 2
    await client.close()


@pytest.mark.asyncio
async def test_no_retry_on_404() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404, json={"error": "missing"})

    client = HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=3,
        backoff_base_seconds=0,
        sleep=_noop_sleep,
    )
    with pytest.raises(ProviderError) as exc_info:
        await client.get_json("https://example.invalid")
    assert exc_info.value.code == "http_error"
    assert exc_info.value.status_code == 404
    assert calls == 1
    await client.close()


@pytest.mark.asyncio
async def test_invalid_json() -> None:
    client = HttpClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"not-json")
        ),
        max_retries=0,
    )
    with pytest.raises(ProviderError) as exc_info:
        await client.get_json("https://example.invalid")
    assert exc_info.value.code == "invalid_json"
    await client.close()


@pytest.mark.asyncio
async def test_retry_after_header_is_used() -> None:
    delays = []

    async def sleep(seconds: float) -> None:
        delays.append(seconds)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, json={"ok": True})

    client = HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=1,
        backoff_base_seconds=0,
        sleep=sleep,
    )
    assert await client.get_json("https://example.invalid") == {"ok": True}
    assert delays == [2.0]
    await client.close()
