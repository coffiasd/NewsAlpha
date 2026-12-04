from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agent.planner import plan_tools
from agent.schemas import NewsEvent


def _event(event_type: str, news_id: str | None = "eqn_1") -> NewsEvent:
    return NewsEvent(
        news_id=news_id,
        title="HBAR update",
        content="HBAR update body",
        source="test",
        published_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        event_type=event_type,
        related_tokens=["HBAR"],
    )


def test_news_event_plans_all_dimensions() -> None:
    plan = plan_tools(_event("partnership"))
    assert plan.dimensions == ["news", "price", "liquidity", "onchain", "global"]


def test_price_event_skips_full_news_fetch() -> None:
    plan = plan_tools(_event("price_major_move"))
    assert "news" not in plan.dimensions
    assert plan.dimensions == ["price", "liquidity", "global", "onchain"]


def test_event_without_news_id_skips_news() -> None:
    plan = plan_tools(_event("partnership", news_id=None))
    assert "news" not in plan.dimensions


def test_heartbeat_without_news_id_keeps_news() -> None:
    plan = plan_tools(_event("heartbeat", news_id=None))
    assert plan.dimensions == ["news", "price", "liquidity", "onchain", "global"]
