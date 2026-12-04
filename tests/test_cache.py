from __future__ import annotations

import asyncio

import pytest

from market_intelligence.cache.manager import TTLCache, make_cache_key


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.asyncio
async def test_cache_hit_and_expiry() -> None:
    clock = FakeClock()
    cache = TTLCache(clock=clock)
    calls = 0

    async def factory() -> str:
        nonlocal calls
        calls += 1
        return "value"

    first = await cache.get_or_create("key", 10, factory)
    second = await cache.get_or_create("key", 10, factory)
    assert first.value == second.value == "value"
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert calls == 1

    clock.now = 10.0
    third = await cache.get_or_create("key", 10, factory)
    assert third.cache_hit is False
    assert calls == 2


@pytest.mark.asyncio
async def test_cache_single_flight() -> None:
    cache = TTLCache()
    calls = 0

    async def factory() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return "value"

    results = await asyncio.gather(
        *[cache.get_or_create("same-key", 10, factory) for _ in range(8)]
    )
    assert all(result.value == "value" for result in results)
    assert calls == 1
    assert sum(1 for result in results if not result.cache_hit) == 1


@pytest.mark.asyncio
async def test_cache_invalidate() -> None:
    cache = TTLCache()
    await cache.get_or_create("news:a", 10, _value("a"))
    await cache.get_or_create("price:b", 10, _value("b"))
    cache.invalidate("news:")
    assert cache.size == 1
    assert cache._entries.get("price:b") is not None


def test_make_cache_key_is_stable() -> None:
    assert make_cache_key("a", ["b", "c"]) == make_cache_key("a", ["c", "b"])
    assert make_cache_key({"x": 1, "y": 2}) == '{"x": 1, "y": 2}'


def _value(value: str):
    async def factory() -> str:
        return value

    return factory
