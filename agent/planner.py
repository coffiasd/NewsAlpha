"""Simple, explainable tool planning.

The first version does not call all five dimensions blindly. The event type
selects a small plan, which is both cheaper and part of the "smart agent"
story: the agent decides what it needs to know.
"""

from __future__ import annotations

from .schemas import NewsEvent, ToolPlan

PRICE_DRIVEN_EVENTS = {
    "price_major_move",
    "pricechange",
    "price_change",
    "oi",
    "raw_price_move",
}
NEWS_DRIVEN_EVENTS = {
    "heartbeat",
    "listing",
    "delisting",
    "partnership",
    "integration",
    "upgrade",
    "funding",
    "wallet",
    "security",
    "hack",
    "macro",
    "etf",
}


def plan_tools(event: NewsEvent) -> ToolPlan:
    event_type = (event.event_type or "").lower()

    if event_type in PRICE_DRIVEN_EVENTS:
        dimensions = ["price", "liquidity", "global", "onchain"]
        reason = "price-driven event: the news is already the price signal; skip a full news fetch"
    elif event_type in NEWS_DRIVEN_EVENTS:
        dimensions = ["news", "price", "liquidity", "onchain", "global"]
        reason = "news-driven event: read the article and cross-check all market dimensions"
    else:
        dimensions = ["news", "price", "liquidity", "global"]
        reason = "unknown event type: gather core context, skip on-chain until the asset is clear"

    # A scheduled heartbeat is its own news source. Other events need a real
    # news id so the news dimension can fetch the article details.
    if "news" in dimensions and not event.news_id and event_type != "heartbeat":
        dimensions.remove("news")

    # Preserve order and remove duplicates.
    seen = set()
    unique = []
    for dimension in dimensions:
        if dimension in seen:
            continue
        seen.add(dimension)
        unique.append(dimension)

    return ToolPlan(dimensions=unique, reason=reason)
