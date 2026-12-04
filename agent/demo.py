#!/usr/bin/env python3
"""Run the first-version agent against deterministic fixtures.

Examples:
    python -m agent.demo --scenario buy
    python -m agent.demo --scenario sell
    python -m agent.demo --scenario hold
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone

from market_intelligence.fixtures import build_fixture_app

from .config import AgentSettings
from .graph import TradingAgent
from .memory import DecisionMemory
from .portfolio import PortfolioService, StaticPortfolioProvider
from .schemas import NewsEvent, PortfolioSnapshot, Position


def _event(scenario: str) -> NewsEvent:
    now = datetime.now(timezone.utc) - timedelta(minutes=10)
    if scenario == "sell":
        return NewsEvent(
            news_id="eqn_fixture_sell",
            title="HBAR deposit/withdrawal suspension on a Korean exchange",
            content="A Korean exchange temporarily suspended HBAR deposits and withdrawals.",
            source="fixture_exchange",
            published_at=now,
            event_type="wallet",
            related_tokens=["HBAR"],
            channels=["korea"],
        )
    return NewsEvent(
        news_id="eqn_fixture_1",
        title="HBAR ecosystem partnership announced",
        content="A new HBAR ecosystem partnership was announced.",
        source="fixture_news",
        published_at=now,
        event_type="partnership",
        related_tokens=["HBAR"],
        channels=["main"],
    )


def _portfolio(scenario: str) -> PortfolioSnapshot:
    if scenario == "buy":
        return PortfolioSnapshot(
            source="fixture_vault",
            equity_usd=300.0,
            cash_usd=300.0,
            positions=[],
            daily_remaining_usd=50.0,
            max_trade_usd=5.0,
            max_open_positions=3,
        )
    if scenario == "sell":
        return PortfolioSnapshot(
            source="fixture_vault",
            equity_usd=250.0,
            cash_usd=250.0,
            positions=[
                Position(
                    asset="HBAR",
                    quantity=40.0,
                    entry_price_usd=0.12,
                    market_price_usd=0.11,
                    take_profit_pct=5.0,
                    stop_loss_pct=2.5,
                )
            ],
            daily_remaining_usd=50.0,
            max_trade_usd=5.0,
            max_open_positions=3,
        )
    return PortfolioSnapshot(
        source="fixture_vault",
        equity_usd=0.0,
        cash_usd=0.0,
        positions=[],
        daily_remaining_usd=0.0,
        max_trade_usd=0.0,
    )


async def run(scenario: str, json_only: bool = False) -> None:
    market = build_fixture_app()
    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(_portfolio(scenario))
        ),
        settings=AgentSettings(),
        memory=memory,
    )
    try:
        result = await agent.run(_event(scenario), asset="HBAR", execute=False)
        print(
            json.dumps(
                result.decision.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
        )
        if json_only:
            return
        print("\nTRACE")
        print(
            json.dumps(
                [step.model_dump(mode="json") for step in result.state.trace],
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        await market.close()
        memory.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=["buy", "sell", "hold"], default="buy")
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Print only the decision JSON (no trace).",
    )
    args = parser.parse_args()
    asyncio.run(run(args.scenario, json_only=args.json_only))


if __name__ == "__main__":
    main()
