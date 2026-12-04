#!/usr/bin/env python3
"""Call the market intelligence tools independently.

Examples:
    python examples/run_tools.py --mock --tool all
    python examples/run_tools.py --tool get_recent_crypto_news
    python examples/run_tools.py --tool get_token_market_data --token HBAR
    python examples/run_tools.py --mock --tool all --output-dir examples/example_outputs
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market_intelligence.app import MarketIntelligence  # noqa: E402
from market_intelligence.fixtures import build_fixture_app  # noqa: E402

ALL_TOOLS = [
    "get_recent_crypto_news",
    "get_news_details",
    "get_token_market_data",
    "get_market_liquidity",
    "get_token_onchain_activity",
    "get_global_market_regime",
]


def build_calls(args: argparse.Namespace) -> List[tuple[str, Dict[str, Any]]]:
    details_id = args.news_id or ("eqn_fixture_1" if args.mock else "19026")
    calls = [
        (
            "get_recent_crypto_news",
            {
                "token": args.token,
                "time_range": args.time_range,
                "limit": 5,
            },
        ),
        ("get_news_details", {"news_id": details_id}),
        (
            "get_token_market_data",
            {
                "token": args.token,
                "timeframe": "1h",
                "lookback": "24h",
                "include_ohlcv": False,
            },
        ),
        (
            "get_market_liquidity",
            {"token": args.token, "trade_size_usd": args.trade_size_usd},
        ),
        ("get_token_onchain_activity", {"token": args.token, "time_range": "24h"}),
        ("get_global_market_regime", {"target_token": args.token, "time_range": "24h"}),
    ]
    if args.tool == "all":
        return calls
    return [call for call in calls if call[0] == args.tool]


async def run(args: argparse.Namespace) -> int:
    app: MarketIntelligence = build_fixture_app() if args.mock else MarketIntelligence()
    output_dir = Path(args.output_dir) if args.output_dir else None
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)

    try:
        for name, params in build_calls(args):
            response = await app.call_tool(name, **params)
            payload = response.model_dump(mode="json")
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            print(f"\n=== {name} ({payload['status']}) ===")
            print(text)
            if output_dir is not None:
                path = output_dir / f"{name}.json"
                path.write_text(text + "\n", encoding="utf-8")
                print(f"wrote {path}")
    finally:
        await app.close()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tool",
        default="all",
        choices=["all", *ALL_TOOLS],
        help="Tool to call (default: all).",
    )
    parser.add_argument("--token", default="HBAR", help="Token symbol.")
    parser.add_argument("--time-range", default="30d", help="News lookback.")
    parser.add_argument("--news-id", default=None, help="News id for get_news_details.")
    parser.add_argument(
        "--trade-size-usd",
        type=float,
        default=50_000,
        help="Trade size used for liquidity/slippage simulation.",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use deterministic fixture providers instead of live providers.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Write one JSON file per tool into this directory.",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
