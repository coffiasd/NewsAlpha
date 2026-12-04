#!/usr/bin/env python3
"""Run the agent on a live/real news id.

The first version will usually return HOLD unless live providers and a real
portfolio snapshot are configured. Use `python -m agent.demo --scenario buy`
for the deterministic demo.

Examples:
    AGENT_PORTFOLIO_PATH=./portfolio.json python -m agent.cli --news-id 19026 --asset HBAR
    python -m agent.cli --news-id 19026 --asset HBAR --execute
"""

from __future__ import annotations

import argparse
import asyncio
import json

from market_intelligence.app import MarketIntelligence

from .errors import AgentError
from .graph import build_agent


async def run(news_id: str, asset: str, execute: bool, json_only: bool = False) -> int:
    market = MarketIntelligence()
    agent = build_agent(market=market)
    try:
        result = await agent.run_news_id(news_id, asset=asset, execute=execute)
        print(json.dumps(result.decision.model_dump(mode="json"), ensure_ascii=False, indent=2))
        if json_only:
            return 0
        print("\nTRACE")
        print(
            json.dumps(
                [step.model_dump(mode="json") for step in result.state.trace],
                ensure_ascii=False,
                indent=2,
            )
        )
        if result.execution is not None:
            print("\nEXECUTION")
            print(json.dumps(result.execution.model_dump(mode="json"), indent=2))
        return 0
    except AgentError as exc:
        print(json.dumps({"error": exc.code, "message": exc.message}, indent=2))
        return 2
    finally:
        agent.memory.close()
        await market.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--news-id", required=True, help="EQN news id, e.g. 19026")
    parser.add_argument("--asset", default="HBAR", help="Target asset symbol")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Call the executor after the signal (default executor skips)",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Print only the decision JSON (no trace).",
    )
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(run(args.news_id, args.asset, args.execute, args.json_only))
    )


if __name__ == "__main__":
    main()
