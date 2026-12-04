from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.http.client import HttpClient
from market_intelligence.news.provider import EqnNewsProvider
from market_intelligence.news.service import NewsService


def _item(no: int, title: str, published: datetime, *, coins=None, event_type="listing"):
    return {
        "no": no,
        "time": published.isoformat().replace("+00:00", "Z"),
        "channels": ["main"],
        "source": "TestSource",
        "zh": title,
        "en": title,
        "coins": coins or [],
        "url": f"https://eqn.news/main/{no}",
        "source_url": None,
        "ai": {"summary": {"type": event_type}} if event_type else None,
    }


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/news/19026"):
        return httpx.Response(
            200,
            json={
                **_item(19026, "Detail title", datetime.now(timezone.utc), coins=["HBAR"]),
                "body": "Full body",
                "images": ["https://example.invalid/image.png"],
                "telegram": ["https://t.me/example/1"],
                "data": {"signal": "price_major_move"},
            },
        )
    if request.url.path.endswith("/news/404"):
        return httpx.Response(404, json={"error": "not found"})
    if request.url.path.endswith("/news"):
        now = datetime.now(timezone.utc)
        duplicate = _item(2, "HBAR listing duplicate", now - timedelta(minutes=10), coins=["HBAR"])
        duplicate["url"] = "https://eqn.news/main/1"
        return httpx.Response(
            200,
            json={
                "items": [
                    _item(1, "HBAR listing", now - timedelta(minutes=5), coins=["HBAR"]),
                    duplicate,
                    _item(3, "Old news", now - timedelta(days=3), coins=["HBAR"]),
                    _item(4, "BTC market", now - timedelta(minutes=20), coins=["BTC"], event_type="wallet"),
                ]
            },
        )
    return httpx.Response(404)


async def _noop_sleep(_: float) -> None:
    return None


def _service(handler=_handler, *, max_retries: int = 0) -> NewsService:
    settings = Settings(eqn_rest_url="https://api.eqn.news/public/v1")
    http = HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=max_retries,
        backoff_base_seconds=0,
        sleep=_noop_sleep,
    )
    provider = EqnNewsProvider(settings, http)
    return NewsService(settings, http, TTLCache(), provider)


@pytest.mark.asyncio
async def test_recent_news_normalizes_filters_and_dedupes() -> None:
    service = _service()
    response = await service.get_recent_crypto_news(
        token="HBAR", time_range="24h", limit=10
    )
    assert response.status.value == "success"
    assert response.data is not None
    assert response.data.count == 1
    assert response.data.deduplicated_count == 1
    assert response.data.items[0].news_id == "eqn_1"
    assert response.data.items[0].related_tokens == ["HBAR"]
    assert response.data.items[0].event_type == "listing"


@pytest.mark.asyncio
async def test_event_type_filter() -> None:
    service = _service()
    response = await service.get_recent_crypto_news(
        token="HBAR", time_range="24h", limit=10, event_types=["wallet"]
    )
    assert response.status.value == "success"
    assert response.data is not None
    assert response.data.count == 0


@pytest.mark.asyncio
async def test_news_details() -> None:
    service = _service()
    response = await service.get_news_details(news_id="eqn_19026")
    assert response.tool == "get_news_details"
    assert response.status.value == "success"
    assert response.data is not None
    assert response.data.news_id == "eqn_19026"
    assert response.data.body == "Full body"
    assert response.data.images == ["https://example.invalid/image.png"]


@pytest.mark.asyncio
async def test_news_details_404_is_unavailable() -> None:
    service = _service()
    response = await service.get_news_details(news_id="404")
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "news_not_found"


@pytest.mark.asyncio
async def test_rate_limit_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"items": []})

    service = _service(handler, max_retries=1)
    response = await service.get_recent_crypto_news(token="HBAR", limit=5)
    assert calls == 2
    assert response.status.value == "success"
    assert response.data is not None
    assert response.data.count == 0


@pytest.mark.asyncio
async def test_timeout_is_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    service = _service(handler)
    response = await service.get_recent_crypto_news(token="HBAR", limit=5)
    assert response.status.value == "error"
    assert response.errors[0].code == "timeout"


@pytest.mark.asyncio
async def test_invalid_limit_and_time_range() -> None:
    service = _service()
    assert (await service.get_recent_crypto_news(limit=0)).status.value == "error"
    assert (
        await service.get_recent_crypto_news(time_range="forever")
    ).status.value == "error"
