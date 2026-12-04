#!/usr/bin/env python3
"""NewsAlpha heartbeat demo.

Pipeline per tick:
  BTC market heartbeat (live 5-dim intelligence)
    -> BUY / SELL / HOLD signal
    -> map the BTC signal to the testnet-tradable WHBAR proxy
    -> NewsAlphaVault.buy/sell on Hedera testnet
    -> one HCS TRADE_EXECUTED message

Run one tick:
    python -m demo.heartbeat --once

Run every 5 minutes:
    python -m demo.heartbeat
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv

from agent.config import AgentSettings
from agent.graph import TradingAgent
from agent.hcs import HcsConfig, HcsRecorder
from agent.memory import DecisionMemory
from agent.portfolio import PortfolioService, StaticPortfolioProvider
from agent.schemas import (
    Decision,
    ExecutionResult,
    NewsEvent,
    PortfolioSnapshot,
    Position,
    SignalAction,
)
from agent.testnet_executor import CastVaultExecutor
from market_intelligence.app import build_market_intelligence

load_dotenv()

EQN_REST_URL = os.getenv("EQN_REST_URL", "https://api.eqn.news/public/v1/news")
WHBAR_ADDRESS = os.getenv(
    "TRADE_TOKEN", "0x0000000000000000000000000000000000003aD2"
)
USDC_ADDRESS = os.getenv(
    "QUOTE_TOKEN", "0x0000000000000000000000000000000000001549"
)
STATE_FILE = Path(__file__).with_name("heartbeat_state.json")


def load_position_open(default: bool = True) -> bool:
    try:
        return bool(json.loads(STATE_FILE.read_text())["btc_position_open"])
    except Exception:
        return default


def save_position_open(value: bool) -> None:
    STATE_FILE.write_text(
        json.dumps(
            {
                "btc_position_open": value,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        )
        + "\n"
    )


@dataclass
class DemoConfig:
    analysis_asset: str
    trade_asset: str
    onchain_asset: str
    interval_seconds: int
    position_usd: float
    max_trade_usd: float
    max_buy_usdc: float
    max_sell_asset: float
    execute: bool

    @classmethod
    def from_env(cls) -> "DemoConfig":
        return cls(
            analysis_asset=os.getenv("DEMO_ANALYSIS_ASSET", "BTC").upper(),
            trade_asset=os.getenv("DEMO_TRADE_ASSET", "WHBAR").upper(),
            onchain_asset=os.getenv("DEMO_ONCHAIN_ASSET", "HBAR").upper(),
            interval_seconds=int(os.getenv("DEMO_INTERVAL_SECONDS", "300")),
            position_usd=float(os.getenv("DEMO_POSITION_USD", "5")),
            max_trade_usd=float(os.getenv("DEMO_MAX_TRADE_USD", "2")),
            max_buy_usdc=float(os.getenv("DEMO_MAX_BUY_USDC", "0.9")),
            max_sell_asset=float(os.getenv("DEMO_MAX_SELL_ASSET", "10")),
            execute=os.getenv("DEMO_EXECUTE", "true").lower()
            in {"1", "true", "yes", "on"},
        )


async def latest_btc_headline(http: Any) -> Optional[str]:
    """Latest EQN major headline that mentions BTC, if there is one."""

    try:
        payload = await http.get_json(
            EQN_REST_URL,
            params={"channel": "major", "limit": 20},
            source="eqn-heartbeat",
        )
        for item in payload.get("items", []):
            text = f"{item.get('en') or ''} {item.get('zh') or ''}".upper()
            coins = [str(c).upper() for c in item.get("coins") or []]
            if "BTC" in text or "BITCOIN" in text or "BTC" in coins:
                return (item.get("en") or item.get("zh") or "").strip()
    except Exception:
        return None
    return None


def build_portfolio(price: float, position_usd: float) -> PortfolioSnapshot:
    positions = []
    if position_usd > 0:
        positions.append(
            Position(
                asset="BTC",
                quantity=position_usd / price,
                entry_price_usd=price,
                stop_loss_pct=10.0,
                take_profit_pct=20.0,
            )
        )
    return PortfolioSnapshot(
        source="heartbeat",
        equity_usd=300.0,
        cash_usd=300.0 - position_usd,
        positions=positions,
        daily_remaining_usd=50.0,
        max_trade_usd=5.0,
    )


async def run_tick(
    tick: int,
    *,
    config: DemoConfig,
    market: Any,
    executor: Optional[CastVaultExecutor],
    recorder: Optional[HcsRecorder],
    btc_position_open: bool,
) -> Dict[str, Any]:
    started = time.time()
    now = datetime.now(timezone.utc)
    settings = AgentSettings.from_env()

    btc = await market.price.get_token_market_data(
        token=config.analysis_asset, timeframe="1h", lookback="24h"
    )
    btc_price = btc.data.current_price_usd if btc.data else None
    if not btc_price:
        raise RuntimeError("BTC price unavailable")

    headline = await latest_btc_headline(market.http)
    title = (
        f"BTC heartbeat: {headline}"
        if headline
        else "BTC 5-minute heartbeat: market conditions update"
    )
    event = NewsEvent(
        title=title,
        content="Scheduled heartbeat: re-check the BTC market and act if the signal is actionable.",
        source="heartbeat",
        published_at=now,
        event_type="heartbeat",
        related_tokens=["BTC"],
    )

    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(
                build_portfolio(
                    btc_price, config.position_usd if btc_position_open else 0.0
                )
            )
        ),
        settings=settings,
        memory=memory,
    )
    try:
        result = await agent.run(
            event,
            config.analysis_asset,
            execute=False,
            onchain_asset=config.onchain_asset,
        )
    finally:
        memory.close()

    decision = result.decision
    statuses = (
        result.state.evidence.tool_statuses if result.state.evidence else {}
    )
    summary: Dict[str, Any] = {
        "tick": tick,
        "time": now.isoformat(),
        "signal": {
            "asset": config.analysis_asset,
            "action": decision.action.value,
            "score": round(decision.score, 4),
            "confidence": round(decision.confidence, 4),
            "data_quality": round(decision.data_quality, 4),
            "why": decision.why,
        },
        "dimensions": statuses,
    }

    if decision.action not in {SignalAction.BUY, SignalAction.SELL}:
        summary["trade"] = None
        summary["execution"] = None
        summary["hcs"] = None
        return summary

    hbar = await market.price.get_token_market_data(
        token="HBAR", timeframe="1h", lookback="24h"
    )
    hbar_price = hbar.data.current_price_usd if hbar.data else None
    if not hbar_price:
        raise RuntimeError("HBAR price unavailable")

    size_usd = min(max(decision.size_usd, settings.min_trade_usd), config.max_trade_usd)
    expected_asset = size_usd / hbar_price

    if decision.action == SignalAction.SELL:
        units = int(expected_asset * 10**8)
        units = min(units, int(config.max_sell_asset * 10**8))
        if executor is not None:
            available = await executor.balance_of(WHBAR_ADDRESS)
            units = min(units, available)
        if units <= 0:
            summary.update(trade=None, execution=None, hcs=None, note="no WHBAR")
            return summary
        asset_amount = units / 10**8
        trade_usd = asset_amount * hbar_price
    else:
        usdc_units = int(size_usd * 10**6)
        usdc_units = min(usdc_units, int(config.max_buy_usdc * 10**6))
        if executor is not None:
            available = await executor.balance_of(USDC_ADDRESS)
            usdc_units = min(usdc_units, available)
        if usdc_units <= 0:
            summary.update(trade=None, execution=None, hcs=None, note="no USDC")
            return summary
        trade_usd = usdc_units / 10**6
        asset_amount = trade_usd / hbar_price
        units = int(asset_amount * 10**8)

    trade_decision = decision.model_copy(
        update={
            "asset": config.trade_asset,
            "size_usd": round(trade_usd, 6),
            "size_asset": asset_amount,
            "entry_price_usd": hbar_price,
            "why": (
                f"{decision.why} | {config.analysis_asset} "
                f"{decision.action.value} signal mapped to {config.trade_asset} "
                "testnet proxy"
            ),
        }
    )

    summary["trade"] = {
        "asset": config.trade_asset,
        "action": trade_decision.action.value,
        "size_usd": round(trade_usd, 6),
        "size_asset": round(asset_amount, 8),
        "units": units,
        "hbar_price_usd": hbar_price,
    }

    if executor is None:
        execution = ExecutionResult(
            status="paper_filled",
            tx_id=f"paper_{decision.decision_id}",
            message="vault execution disabled (DEMO_EXECUTE=false)",
        )
    else:
        execution = await executor.execute(trade_decision)

    summary["execution"] = execution.model_dump(mode="json")

    if recorder is not None:
        receipt = await asyncio.to_thread(
            recorder.record_trade,
            trade_decision,
            execution,
            amount_out_units=None,
            tx_id=execution.tx_id,
            metadata={
                "signal_asset": config.analysis_asset,
                "signal_action": decision.action.value,
                "signal_score": round(decision.score, 4),
                "signal_confidence": round(decision.confidence, 4),
                "trade_asset": config.trade_asset,
                "mapping": f"{config.analysis_asset} signal -> {config.trade_asset} testnet proxy",
            },
        )
        summary["hcs"] = receipt.model_dump(mode="json")

    summary["elapsed_ms"] = round((time.time() - started) * 1000, 1)
    return summary


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="run a single tick")
    parser.add_argument(
        "--interval", type=int, default=None, help="override heartbeat seconds"
    )
    args = parser.parse_args()

    config = DemoConfig.from_env()
    if args.interval is not None:
        config.interval_seconds = args.interval
    if args.once:
        config.interval_seconds = 0

    executor = CastVaultExecutor.from_env() if config.execute else None
    recorder = HcsRecorder.from_env() if os.getenv("HCS_TOPIC_ID") else None

    market = build_market_intelligence()
    tick = 0
    position_open = load_position_open()
    try:
        while True:
            tick += 1
            try:
                summary = await run_tick(
                    tick,
                    config=config,
                    market=market,
                    executor=executor,
                    recorder=recorder,
                    btc_position_open=position_open,
                )
                # A filled SELL closes the paper BTC position; a BUY opens it.
                execution = summary.get("execution") or {}
                if execution.get("status") == "filled":
                    action = (summary.get("trade") or {}).get("action")
                    position_open = action == "BUY"
                    save_position_open(position_open)
                print(json.dumps(summary, ensure_ascii=False, default=str), flush=True)
            except Exception as exc:  # keep the heartbeat alive
                print(
                    json.dumps(
                        {"tick": tick, "error": type(exc).__name__, "message": str(exc)}
                    ),
                    flush=True,
                )

            if config.interval_seconds <= 0:
                break
            await asyncio.sleep(config.interval_seconds)
    finally:
        await market.close()
        if recorder is not None:
            recorder.close()


if __name__ == "__main__":
    asyncio.run(main())
