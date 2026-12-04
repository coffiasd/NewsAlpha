"""EQN News provider and normalization/deduplication helpers.

This reuses the existing NewsAlpha EQN integration contract:
  GET {EQN_REST_URL}/news?channel=&coin=&limit=&before=
  GET {EQN_REST_URL}/news/{no}

The collector in main.py remains the real-time path; this provider is the
request/response tool path for the agent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit, urlunsplit

from ..base import parse_duration, parse_iso8601, utcnow
from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from .models import NewsDetails, NewsItem

_WHITESPACE_RE = re.compile(r"\s+")
_NON_WORD_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+", re.IGNORECASE)


def normalize_news_id(value: str) -> Optional[str]:
    """Accept '19026', 'eqn_19026' or an eqn.news URL."""

    text = (value or "").strip()
    if not text:
        return None
    if text.startswith("http://") or text.startswith("https://"):
        text = text.rstrip("/").split("/")[-1]
    if text.lower().startswith("eqn_"):
        text = text[4:]
    text = text.lstrip("#")
    return text if text.isdigit() else None


def _normalize_title(title: str) -> str:
    return _NON_WORD_RE.sub(" ", _WHITESPACE_RE.sub(" ", title.lower())).strip()


def _normalize_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
        return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
    except ValueError:
        return url.strip() or None


def _content_tokens(text: str) -> set:
    normalized = _normalize_title(text)
    if not normalized:
        return set()
    # Word tokens for latin text plus character bigrams for CJK / compact text.
    tokens = set(normalized.split())
    compact = normalized.replace(" ", "")
    tokens.update(compact[index : index + 2] for index in range(max(0, len(compact) - 1)))
    return tokens


def _jaccard(left: str, right: str) -> float:
    left_tokens = _content_tokens(left)
    right_tokens = _content_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    intersection = len(left_tokens & right_tokens)
    union = len(left_tokens | right_tokens)
    return intersection / union if union else 0.0


def dedupe_news(items: Sequence[NewsItem], similarity_threshold: float = 0.92) -> Tuple[List[NewsItem], int]:
    """Remove repeated articles while preserving the newest item.

    A duplicate is detected by:
    - normalized URL
    - normalized title
    - high content similarity (Jaccard)
    """

    kept: List[NewsItem] = []
    seen_urls: set = set()
    seen_titles: set = set()
    removed = 0

    for item in items:
        normalized_url = _normalize_url(item.url)
        normalized_title = _normalize_title(item.title)
        if normalized_url and normalized_url in seen_urls:
            removed += 1
            continue
        if normalized_title and normalized_title in seen_titles:
            removed += 1
            continue

        duplicate = False
        for existing in kept:
            if normalized_title and _jaccard(item.title, existing.title) >= similarity_threshold:
                duplicate = True
                break
            if item.content and existing.content:
                if _jaccard(item.content, existing.content) >= similarity_threshold:
                    duplicate = True
                    break
        if duplicate:
            removed += 1
            continue

        kept.append(item)
        if normalized_url:
            seen_urls.add(normalized_url)
        if normalized_title:
            seen_titles.add(normalized_title)

    return kept, removed


def filter_by_time_range(items: Iterable[NewsItem], time_range: str) -> List[NewsItem]:
    delta = parse_duration(time_range)
    cutoff = utcnow() - delta
    return [item for item in items if item.published_at >= cutoff]


def filter_by_event_types(
    items: Iterable[NewsItem], event_types: Optional[Sequence[str]]
) -> List[NewsItem]:
    if not event_types:
        return list(items)
    wanted = {value.strip().lower() for value in event_types if value.strip()}
    return [
        item
        for item in items
        if item.event_type is not None and item.event_type.lower() in wanted
    ]


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if str(item).strip()]
    return []


def _first_line(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return _WHITESPACE_RE.sub(" ", value.replace("\r", "\n").split("\n")[0]).strip() or None


def _matches_token(item: NewsItem, token: str) -> bool:
    normalized = token.strip().upper()
    if not normalized:
        return True
    if normalized in {value.upper() for value in item.related_tokens}:
        return True
    text = f"{item.title} {item.content or ''}".upper()
    if f"{normalized}USDT" in text or f"{normalized}USDC" in text or f"{normalized}/" in text:
        return True
    return re.search(rf"(?<![A-Z0-9]){re.escape(normalized)}(?![A-Z0-9])", text) is not None


@dataclass
class NewsListResult:
    items: List[NewsItem]
    source: str
    data_timestamp: Optional[datetime]
    raw_count: int
    deduplicated_count: int


class NewsProvider:
    name = "news_provider"

    async def list_news(
        self,
        *,
        token: Optional[str],
        time_range: str,
        limit: int,
        event_types: Optional[Sequence[str]],
    ) -> NewsListResult:  # pragma: no cover - interface
        raise NotImplementedError

    async def get_news(self, news_id: str) -> Optional[NewsDetails]:  # pragma: no cover
        raise NotImplementedError


class EqnNewsProvider(NewsProvider):
    name = "eqn_news"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        base_url = settings.eqn_rest_url.rstrip("/")
        # The collector keeps /news in EQN_REST_URL; accept both forms.
        if base_url.endswith("/news"):
            base_url = base_url[: -len("/news")]
        self.base_url = base_url

    async def list_news(
        self,
        *,
        token: Optional[str],
        time_range: str,
        limit: int,
        event_types: Optional[Sequence[str]],
    ) -> NewsListResult:
        # Fetch extra rows because time filtering and dedupe happen locally.
        fetch_limit = min(50, max(limit * 2, 20))
        params: Dict[str, Any] = {"limit": fetch_limit}
        channel = (self.settings.eqn_news_channel or "all").strip()
        if channel:
            params["channel"] = channel
        if token:
            params["coin"] = token.strip().upper()

        try:
            payload = await self.http.get_json(
                f"{self.base_url}/news", params=params, source=self.name
            )
        except ProviderError:
            raise

        raw_items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(raw_items, list):
            raise ProviderError(
                "invalid_json",
                "EQN news response did not contain an items array",
                source=self.name,
            )

        items = [self._to_item(raw) for raw in raw_items if isinstance(raw, dict)]
        raw_count = len(items)
        if token:
            items = [item for item in items if _matches_token(item, token)]
        items = filter_by_time_range(items, time_range)
        items = filter_by_event_types(items, event_types)
        items.sort(key=lambda item: item.published_at, reverse=True)
        items, deduplicated_count = dedupe_news(items)
        items = items[:limit]

        data_timestamp = items[0].published_at if items else None
        return NewsListResult(
            items=items,
            source=self.name,
            data_timestamp=data_timestamp,
            raw_count=raw_count,
            deduplicated_count=deduplicated_count,
        )

    async def get_news(self, news_id: str) -> Optional[NewsDetails]:
        normalized = normalize_news_id(news_id)
        if normalized is None:
            raise ProviderError(
                "invalid_news_id",
                f"invalid news id {news_id!r}",
                source=self.name,
            )

        try:
            payload = await self.http.get_json(
                f"{self.base_url}/news/{normalized}", source=self.name
            )
        except ProviderError as exc:
            if exc.status_code == 404:
                return None
            raise

        if not isinstance(payload, dict):
            raise ProviderError(
                "invalid_json",
                "EQN news detail response was not an object",
                source=self.name,
            )
        return self._to_details(payload)

    def _to_item(self, raw: Dict[str, Any]) -> NewsItem:
        title = _first_line(raw.get("zh")) or _first_line(raw.get("en")) or "(untitled)"
        content = _first_line(raw.get("zh")) or _first_line(raw.get("en"))
        published_at = parse_iso8601(str(raw.get("time")))
        data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
        ai = raw.get("ai") if isinstance(raw.get("ai"), dict) else {}
        summary = ai.get("summary") if isinstance(ai.get("summary"), dict) else {}

        event_type = summary.get("type") or data.get("signal") or data.get("kind_rule")
        related_tokens = _as_list(raw.get("coins")) or _as_list(data.get("symbols"))
        related_protocols = _as_list(data.get("protocol")) or _as_list(data.get("protocols"))

        return NewsItem(
            news_id=f"eqn_{raw.get('no')}",
            title=title,
            content=content,
            source=str(raw.get("source") or "EquationNews"),
            published_at=published_at,
            url=raw.get("url") or raw.get("source_url"),
            related_tokens=related_tokens,
            related_protocols=related_protocols,
            event_type=str(event_type) if event_type else None,
            retrieved_at=utcnow(),
            channels=_as_list(raw.get("channels")),
        )

    def _to_details(self, raw: Dict[str, Any]) -> NewsDetails:
        item = self._to_item(raw)
        body = raw.get("body")
        if isinstance(body, str) and body.strip():
            content = body.strip()
        else:
            content = item.content
        images = _as_list(raw.get("images"))
        telegram = _as_list(raw.get("telegram"))
        ai = raw.get("ai") if isinstance(raw.get("ai"), dict) else None
        structured = raw.get("data") if isinstance(raw.get("data"), dict) else None

        return NewsDetails(
            **item.model_dump(exclude={"content"}),
            content=content,
            body=body if isinstance(body, str) else None,
            source_url=raw.get("source_url"),
            images=images,
            telegram=telegram,
            structured_data=structured,
            ai=ai,
        )


class StaticNewsProvider(NewsProvider):
    """Fixture provider for tests, examples and offline development."""

    name = "fixture_news"

    def __init__(
        self,
        items: Sequence[NewsItem],
        details: Optional[Dict[str, NewsDetails]] = None,
    ) -> None:
        self._items = list(items)
        self._details = {key: value for key, value in (details or {}).items()}

    async def list_news(
        self,
        *,
        token: Optional[str],
        time_range: str,
        limit: int,
        event_types: Optional[Sequence[str]],
    ) -> NewsListResult:
        items = list(self._items)
        if token:
            normalized = token.upper()
            items = [
                item
                for item in items
                if normalized in {value.upper() for value in item.related_tokens}
                or normalized in item.title.upper()
            ]
        raw_count = len(items)
        items = filter_by_time_range(items, time_range)
        items = filter_by_event_types(items, event_types)
        items.sort(key=lambda item: item.published_at, reverse=True)
        items, deduplicated_count = dedupe_news(items)
        items = items[:limit]
        return NewsListResult(
            items=items,
            source=self.name,
            data_timestamp=items[0].published_at if items else None,
            raw_count=raw_count,
            deduplicated_count=deduplicated_count,
        )

    async def get_news(self, news_id: str) -> Optional[NewsDetails]:
        if news_id in self._details:
            return self._details[news_id]
        normalized = normalize_news_id(news_id)
        if normalized is None:
            return None
        for key, value in self._details.items():
            if normalize_news_id(key) == normalized:
                return value
        return None
