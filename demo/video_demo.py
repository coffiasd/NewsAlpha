#!/usr/bin/env python3
"""Readable, real testnet run for the demo video.

This is the normal NewsAlpha pipeline with one demo-only setting:
max_priced_in is relaxed so the current bearish BTC signal exercises the
execution and HCS path instead of stopping at the priced-in gate.

Run:
    python -m demo.video_demo
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from agent.config import AgentSettings
from agent.graph import TradingAgent
from agent.hcs import HcsRecorder
from agent.memory import DecisionMemory
from agent.portfolio import PortfolioService, StaticPortfolioProvider
from agent.schemas import (
    NewsEvent,
    PortfolioSnapshot,
    Position,
    SignalAction,
)
from agent.testnet_executor import CastVaultExecutor
from demo.heartbeat import latest_btc_headline
from market_intelligence.app import build_market_intelligence

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
RUN_FILE = ROOT / "demo" / "video_run.json"

B = "\033[1m"
DIM = "\033[2m"
C = "\033[36m"
G = "\033[32m"
Y = "\033[33m"
R = "\033[31m"
X = "\033[0m"


def line(label: str, value: str) -> None:
    print(f"      {label:<12} {value}")


async def main() -> None:
    print(f"{B}NewsAlpha{X}  ·  live testnet demo")
    print(f"{DIM}Hedera testnet · BTC analysis · WHBAR execution{X}\n")

    market = build_market_intelligence()
    btc = await market.price.get_token_market_data(
        token="BTC", timeframe="1h", lookback="24h"
    )
    btc_price = btc.data.current_price_usd
    headline = await latest_btc_headline(market.http)
    event = NewsEvent(
        title=(
            f"BTC: {headline}"
            if headline
            else "BTC 5-minute heartbeat: market conditions"
        ),
        content="Live BTC market check across news, price, liquidity, on-chain and macro.",
        source="eqn/heartbeat",
        published_at=datetime.now(timezone.utc),
        event_type="macro",
        related_tokens=["BTC"],
    )

    print(f"{C}[1/5]{X} BTC market + five dimensions")
    settings = dataclasses.replace(
        AgentSettings.from_env(), max_priced_in=1.01, sell_threshold=-0.20
    )
    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(
                PortfolioSnapshot(
                    source="video-demo",
                    equity_usd=300.0,
                    cash_usd=295.0,
                    positions=[
                        Position(
                            asset="BTC",
                            quantity=5.0 / btc_price,
                            entry_price_usd=btc_price,
                            stop_loss_pct=10.0,
                            take_profit_pct=20.0,
                        )
                    ],
                    daily_remaining_usd=50.0,
                    max_trade_usd=5.0,
                )
            )
        ),
        settings=settings,
        memory=memory,
    )
    started = time.time()
    result = await agent.run(
        event, "BTC", execute=False, onchain_asset="HBAR"
    )
    decision = result.decision
    statuses = result.state.evidence.tool_statuses if result.state.evidence else {}
    for dim in ("news", "price", "liquidity", "onchain", "global"):
        value = statuses.get(dim, "unavailable")
        color = G if value == "success" else Y if value == "partial" else R
        line(dim, f"{color}{value}{X}")
    line("elapsed", f"{time.time() - started:.1f}s")

    print(f"\n{C}[2/5]{X} signal")
    action_color = G if decision.action == SignalAction.BUY else R
    line("action", f"{action_color}{B}{decision.action.value}{X}")
    line("score", f"{decision.score:+.4f}")
    line("confidence", f"{decision.confidence:.4f}")
    line("data_quality", f"{decision.data_quality:.4f}")
    line("why", decision.why)
    line("profile", f"{Y}demo: max_priced_in=1.01 · sell_threshold=-0.20{X}")

    if decision.action not in {SignalAction.BUY, SignalAction.SELL}:
        print(f"\n{R}HOLD — no trade, no HCS write.{X}")
        memory.close()
        await market.close()
        return

    hbar = await market.price.get_token_market_data(
        token="HBAR", timeframe="1h", lookback="24h"
    )
    hbar_price = hbar.data.current_price_usd
    size_usd = min(max(decision.size_usd, 1.0), 2.0)

    executor = CastVaultExecutor.from_env()
    if decision.action == SignalAction.SELL:
        units = int((size_usd / hbar_price) * 10**8)
        units = min(units, int(10 * 10**8), await executor.balance_of(
            "0x0000000000000000000000000000000000003aD2"
        ))
        amount = units / 10**8
        trade_usd = amount * hbar_price
    else:
        units = min(int(size_usd * 10**6), int(0.9 * 10**6))
        trade_usd = units / 10**6
        amount = trade_usd / hbar_price
        units = int(amount * 10**8)

    trade = decision.model_copy(
        update={
            "asset": "WHBAR",
            "size_usd": round(trade_usd, 6),
            "size_asset": amount,
            "entry_price_usd": hbar_price,
            "why": (
                f"{decision.why} | BTC {decision.action.value} mapped to "
                "WHBAR testnet proxy"
            ),
        }
    )
    print(f"\n{C}[3/5]{X} map to WHBAR")
    line("trade", f"{R}{B}{trade.action.value}{X} {amount:.2f} WHBAR")
    line("notional", f"~${trade_usd:.2f}")

    print(f"\n{C}[4/5]{X} NewsAlphaVault → SaucerSwap V2")
    started = time.time()
    execution = await executor.execute(trade)
    line("status", f"{G if execution.status == 'filled' else R}{execution.status}{X}")
    line("tx", execution.tx_id or "-")
    line("elapsed", f"{time.time() - started:.1f}s")

    print(f"\n{C}[5/5]{X} HCS audit")
    recorder = HcsRecorder.from_env()
    receipt = await asyncio.to_thread(
        recorder.record_trade,
        trade,
        execution,
        tx_id=execution.tx_id,
        metadata={
            "signal_asset": "BTC",
            "signal_action": decision.action.value,
            "signal_score": round(decision.score, 4),
            "signal_confidence": round(decision.confidence, 4),
            "trade_asset": "WHBAR",
            "mapping": "BTC signal -> WHBAR testnet proxy",
        },
    )
    line("sequence", str(receipt.sequence_number))
    line("topic", receipt.topic_id)
    line("hashscan", receipt.hashscan_url or "-")

    RUN_FILE.write_text(
        json.dumps(
            {
                "action": trade.action.value,
                "asset": trade.asset,
                "amount": amount,
                "trade_usd": trade_usd,
                "tx_id": execution.tx_id,
                "hcs_sequence": receipt.sequence_number,
                "hcs_topic": receipt.topic_id,
                "decision_id": decision.decision_id,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        )
        + "\n"
    )

    print(f"\n{G}{B}Done.{X}  One real trade, one HCS message.")
    recorder.close()
    memory.close()
    await market.close()


if __name__ == "__main__":
    asyncio.run(main())
