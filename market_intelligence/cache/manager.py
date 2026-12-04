"""TTL cache with single-flight de-duplication."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Generic, Optional, Tuple, TypeVar

T = TypeVar("T")


def make_cache_key(*parts: Any) -> str:
    """Build a stable cache key from scalar/list/dict parts."""

    def _part(value: Any) -> str:
        if isinstance(value, (list, tuple, set)):
            return ",".join(sorted(str(item) for item in value))
        if isinstance(value, dict):
            return json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
        return str(value)

    return "|".join(_part(part) for part in parts)


@dataclass
class CacheResult(Generic[T]):
    value: T
    cache_hit: bool
    age_seconds: float


@dataclass
class _Entry(Generic[T]):
    value: T
    created_at: float
    expires_at: float


class TTLCache:
    """Async TTL cache.

    - concurrent callers for the same key share one in-flight factory call
    - expired entries are removed lazily
    - TTL is per call, so each service can use its own configured TTL
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 1024,
    ) -> None:
        self._clock = clock
        self._max_entries = max_entries
        self._entries: Dict[str, _Entry[Any]] = {}
        self._locks: Dict[str, asyncio.Lock] = {}

    def _now(self) -> float:
        return self._clock()

    def _get_fresh(self, key: str) -> Optional[_Entry[Any]]:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry.expires_at <= self._now():
            self._entries.pop(key, None)
            return None
        return entry

    def _prune(self) -> None:
        now = self._now()
        for key in [k for k, entry in self._entries.items() if entry.expires_at <= now]:
            self._entries.pop(key, None)

        if len(self._entries) > self._max_entries:
            # Drop the oldest entries first.
            ordered = sorted(self._entries.items(), key=lambda item: item[1].created_at)
            for key, _ in ordered[: len(self._entries) - self._max_entries]:
                self._entries.pop(key, None)

    async def get_or_create(
        self,
        key: str,
        ttl_seconds: float,
        factory: Callable[[], Awaitable[T]],
    ) -> CacheResult[T]:
        now = self._now()
        entry = self._get_fresh(key)
        if entry is not None:
            return CacheResult(
                value=entry.value,
                cache_hit=True,
                age_seconds=max(0.0, now - entry.created_at),
            )

        # If TTL is disabled, bypass the cache entirely.
        if ttl_seconds <= 0:
            value = await factory()
            return CacheResult(value=value, cache_hit=False, age_seconds=0.0)

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            # Another caller may have populated the cache while we waited.
            entry = self._get_fresh(key)
            if entry is not None:
                now = self._now()
                return CacheResult(
                    value=entry.value,
                    cache_hit=True,
                    age_seconds=max(0.0, now - entry.created_at),
                )

            value = await factory()
            now = self._now()
            self._entries[key] = _Entry(
                value=value,
                created_at=now,
                expires_at=now + ttl_seconds,
            )
            self._prune()
            return CacheResult(value=value, cache_hit=False, age_seconds=0.0)

    def invalidate(self, prefix: Optional[str] = None) -> None:
        if prefix is None:
            self._entries.clear()
            return
        for key in [k for k in self._entries if k.startswith(prefix)]:
            self._entries.pop(key, None)

    def clear(self) -> None:
        self._entries.clear()

    @property
    def size(self) -> int:
        self._prune()
        return len(self._entries)
