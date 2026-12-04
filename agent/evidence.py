"""Gather the selected dimensions and score data quality."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from .schemas import EvidencePack, NewsEvent, ToolPlan

DIMENSION_WEIGHTS = {
    "news": 0.20,
    "price": 0.30,
    "liquidity": 0.20,
    "onchain": 0.15,
    "global": 0.15,
}
STATUS_QUALITY = {
    "success": 1.0,
    "partial": 0.5,
    "unavailable": 0.0,
    "error": 0.0,
}


async def collect_evidence(
    *,
    market: Any,
    event: NewsEvent,
    asset: str,
    plan: ToolPlan,
    trade_size_usd: Optional[float],
    onchain_asset: Optional[str] = None,
) -> EvidencePack:
    """Call only the dimensions selected by the planner, in parallel."""

    tasks: Dict[str, Any] = {}

    if "news" in plan.dimensions and event.news_id:
        tasks["news"] = market.news.get_news_details(news_id=event.news_id)
    if "price" in plan.dimensions:
        tasks["price"] = market.price.get_token_market_data(
            token=asset, timeframe="1h", lookback="24h"
        )
    if "liquidity" in plan.dimensions:
        tasks["liquidity"] = market.liquidity.get_market_liquidity(
            token=asset,
            trade_size_usd=trade_size_usd or 100.0,
        )
    if "onchain" in plan.dimensions:
        tasks["onchain"] = market.onchain.get_token_onchain_activity(
            token=onchain_asset or asset, time_range="24h", network="hedera"
        )
    if "global" in plan.dimensions:
        tasks["global"] = market.global_market.get_global_market_regime(
            target_token=asset, time_range="24h"
        )

    responses: Dict[str, Any] = {}
    if tasks:
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)
        responses = dict(zip(tasks.keys(), results))

    statuses: Dict[str, str] = {}
    errors: Dict[str, List[str]] = {}
    data: Dict[str, Any] = {}

    for dimension, result in responses.items():
        if isinstance(result, Exception):
            statuses[dimension] = "error"
            errors[dimension] = [f"{type(result).__name__}: {result}"]
            continue

        statuses[dimension] = result.status.value
        errors[dimension] = [error.message for error in result.errors]

        if result.status.value in {"success", "partial"} and result.data is not None:
            data[dimension] = result.data
        if result.metadata.stale and dimension in DIMENSION_WEIGHTS:
            # Stale data is still used for context, but cannot count as strong evidence.
            statuses[dimension] = "partial"

    # If the planner included news but the event itself is the source, count it as usable.
    if "news" in plan.dimensions and "news" not in tasks:
        statuses["news"] = "success"

    planned = [dimension for dimension in plan.dimensions if dimension in DIMENSION_WEIGHTS]
    total_weight = sum(DIMENSION_WEIGHTS[dimension] for dimension in planned)
    quality = 0.0
    if total_weight > 0:
        quality = sum(
            DIMENSION_WEIGHTS[dimension]
            * STATUS_QUALITY.get(statuses.get(dimension, "unavailable"), 0.0)
            for dimension in planned
        ) / total_weight

    missing = [
        dimension
        for dimension in planned
        if statuses.get(dimension) in {"unavailable", "error"}
    ]

    return EvidencePack(
        news=data.get("news"),
        price=data.get("price"),
        liquidity=data.get("liquidity"),
        onchain=data.get("onchain"),
        global_market=data.get("global"),
        tool_statuses=statuses,
        tool_errors=errors,
        quality=max(0.0, min(1.0, quality)),
        missing_dimensions=missing,
    )
