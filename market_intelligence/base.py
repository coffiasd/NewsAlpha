"""Shared service helpers: time parsing, metadata and response envelopes."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .cache.manager import TTLCache
from .config import Settings
from .errors import ProviderError
from .http.client import HttpClient
from .schemas import Metadata, ToolError, ToolResponse, ToolStatus

_DURATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([smhdw])\s*$", re.IGNORECASE)
_DURATION_FACTORS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_iso8601(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return ensure_utc(datetime.fromisoformat(text))


def parse_duration(value: str) -> timedelta:
    match = _DURATION_RE.match(value or "")
    if not match:
        raise ValueError(f"invalid duration {value!r}; expected e.g. 30m, 1h, 24h, 7d")
    amount = float(match.group(1))
    unit = match.group(2).lower()
    if amount <= 0:
        raise ValueError("duration must be positive")
    return timedelta(seconds=amount * _DURATION_FACTORS[unit])


def seconds_since(value: datetime) -> float:
    return max(0.0, (utcnow() - ensure_utc(value)).total_seconds())


class BaseService:
    tool_name = "base"

    def __init__(self, settings: Settings, http: HttpClient, cache: TTLCache) -> None:
        self.settings = settings
        self.http = http
        self.cache = cache

    def _metadata(
        self,
        source: str,
        *,
        data_timestamp: Optional[datetime] = None,
        stale: bool = False,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Metadata:
        retrieved_at = utcnow()
        data_timestamp = ensure_utc(data_timestamp) if data_timestamp is not None else None
        age = (
            max(0.0, (retrieved_at - data_timestamp).total_seconds())
            if data_timestamp is not None
            else None
        )
        return Metadata(
            source=source,
            retrieved_at=retrieved_at,
            data_timestamp=data_timestamp,
            stale=stale,
            age_seconds=age,
            extra=extra or {},
        )

    def _success(
        self,
        data: Any,
        *,
        token: Optional[str],
        source: str,
        data_timestamp: Optional[datetime] = None,
        stale: bool = False,
        extra: Optional[Dict[str, Any]] = None,
        errors: Optional[List[ToolError]] = None,
    ) -> ToolResponse[Any]:
        errors = errors or []
        return ToolResponse(
            tool=self.tool_name,
            status=ToolStatus.PARTIAL if errors else ToolStatus.SUCCESS,
            token=token,
            data=data,
            metadata=self._metadata(
                source, data_timestamp=data_timestamp, stale=stale, extra=extra
            ),
            errors=errors,
        )

    def _unavailable(
        self,
        *,
        token: Optional[str],
        source: str,
        message: str,
        code: str = "unavailable",
        data: Any = None,
        extra: Optional[Dict[str, Any]] = None,
        retryable: bool = False,
    ) -> ToolResponse[Any]:
        return ToolResponse(
            tool=self.tool_name,
            status=ToolStatus.UNAVAILABLE,
            token=token,
            data=data,
            metadata=self._metadata(source, extra=extra),
            errors=[
                ToolError(code=code, message=message, retryable=retryable, source=source)
            ],
        )

    def _error(
        self,
        *,
        token: Optional[str],
        source: str,
        message: str,
        code: str = "internal_error",
        retryable: bool = False,
        data: Any = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> ToolResponse[Any]:
        return ToolResponse(
            tool=self.tool_name,
            status=ToolStatus.ERROR,
            token=token,
            data=data,
            metadata=self._metadata(source, extra=extra),
            errors=[
                ToolError(code=code, message=message, retryable=retryable, source=source)
            ],
        )

    def _from_provider_error(
        self,
        exc: ProviderError,
        *,
        token: Optional[str],
        source: str,
        data: Any = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> ToolResponse[Any]:
        unavailable_codes = {
            "provider_not_configured",
            "not_found",
            "no_data",
            "not_implemented",
        }
        if exc.code in unavailable_codes:
            return self._unavailable(
                token=token,
                source=source,
                message=exc.message,
                code=exc.code,
                data=data,
                extra=extra,
                retryable=exc.retryable,
            )
        return self._error(
            token=token,
            source=source,
            message=exc.message,
            code=exc.code,
            retryable=exc.retryable,
            data=data,
            extra=extra,
        )
