#!/usr/bin/env python3
"""NewsAlpha demo runner.

Modes:
  mock    deterministic fixtures, guaranteed storyline, fastest
  hybrid  synthetic news + live 5-dimension market data
  live    live EQN news id + live market data

Scenarios:
  buy      fresh positive news -> BUY
  hold     price-move event already priced in -> HOLD
  reject   stale news -> REJECT
  sell     open position hits stop loss -> SELL

Examples:
  python -m demo.run_demo --mode mock --scenario buy
  python -m demo.run_demo --mode mock --scenario sell
  python -m demo.run_demo --mode hybrid --scenario buy
  python -m demo.run_demo --mode live --news-id 19026 --scenario hold
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.config import AgentSettings
from agent.executor import ExecutionResult
from agent.graph import TradingAgent
from agent.memory import DecisionMemory
from agent.portfolio import PortfolioService, StaticPortfolioProvider
from agent.schemas import NewsEvent, PortfolioSnapshot, Position, SignalAction
from market_intelligence.app import MarketIntelligence
from market_intelligence.config import Settings
from market_intelligence.fixtures import build_fixture_app

DEMO_DIR = Path(__file__).resolve().parent
STATE_FILE = DEMO_DIR / "state.json"
AUDIT_FILE = DEMO_DIR / "audit_log.jsonl"

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
MAGENTA = "\033[95m"
ACTION_COLORS = {
    "BUY": GREEN,
    "SELL": RED,
    "HOLD": YELLOW,
    "REJECT": MAGENTA,
}


class PaperExecutor:
    """Demo executor: records a paper fill; no tx is sent."""

    async def execute(self, decision) -> ExecutionResult:
        return ExecutionResult(
            status="paper_filled",
            tx_id=f"paper_{decision.decision_id}",
            message=(
                f"simulated {decision.action.value} {decision.asset} "
                f"{decision.size_asset:.4f} at ${decision.entry_price_usd or 0:.6f}"
            ),
        )


def _event(scenario: str, news_id: str = "") -> NewsEvent:
    now = datetime.now(timezone.utc)
    if scenario == "buy":
        return NewsEvent(
            news_id=news_id,
            title="HBAR ecosystem partnership announced",
            content="A new HBAR ecosystem partnership was announced.",
            source="demo_news",
            published_at=now - timedelta(minutes=8),
            url="https://example.invalid/demo/hbar-partnership",
            event_type="partnership",
            related_tokens=["HBAR"],
            channels=["main"],
        )
    if scenario == "sell":
        return NewsEvent(
            news_id=news_id,
            title="HBAR deposit/withdrawal suspension",
            content="A Korean exchange temporarily suspended HBAR deposits.",
            source="demo_news",
            published_at=now - timedelta(minutes=8),
            event_type="wallet",
            related_tokens=["HBAR"],
            channels=["korea"],
        )
    if scenario == "reject":
        return NewsEvent(
            news_id=news_id,
            title="HBAR ecosystem partnership announced",
            content="Old news replay used to demonstrate signal expiry.",
            source="demo_news",
            published_at=now - timedelta(hours=30),
            event_type="partnership",
            related_tokens=["HBAR"],
            channels=["main"],
        )
    # hold: the move is already priced in
    return NewsEvent(
        news_id=news_id,
        title="[HBARUSDT] price surged 8% in the past hour",
        content="Price move monitor; the move has already happened.",
        source="demo_news",
        published_at=now - timedelta(minutes=5),
        event_type="price_major_move",
        related_tokens=["HBAR"],
        channels=["major"],
    )


def _portfolio(scenario: str) -> PortfolioSnapshot:
    if scenario == "sell":
        return PortfolioSnapshot(
            source="demo_vault",
            equity_usd=250.0,
            cash_usd=250.0,
            positions=[
                Position(
                    asset="HBAR",
                    quantity=40.0,
                    entry_price_usd=0.12,
                    market_price_usd=0.11,
                    stop_loss_pct=2.5,
                    take_profit_pct=5.0,
                )
            ],
            daily_remaining_usd=50.0,
            max_trade_usd=5.0,
            max_open_positions=3,
        )
    return PortfolioSnapshot(
        source="demo_vault",
        equity_usd=300.0,
        cash_usd=300.0,
        positions=[],
        daily_remaining_usd=50.0,
        max_trade_usd=5.0,
        max_open_positions=3,
    )


def _title(text: str) -> str:
    print(f"\n{BOLD}{CYAN}{text}{RESET}")


def _line(label: str, value: Any) -> None:
    print(f"  {DIM}{label:<24}{RESET}{value}")


def _print_stage(step: int, total: int, node: str, status: str, detail: str) -> None:
    color = GREEN if status in {"ok", "BUY", "support"} else (
        RED if status in {"SELL", "oppose", "error"} else YELLOW
    )
    print(f"  [{step}/{total}] {color}{node:<10}{RESET} {status:<10} {detail}")


def _evidence_summary(state) -> Dict[str, Any]:
    evidence = state.evidence
    if evidence is None:
        return {}
    return {
        "quality": evidence.quality,
        "statuses": evidence.tool_statuses,
        "missing": evidence.missing_dimensions,
        "news": {
            "title": state.event.title,
            "event_type": state.event.event_type,
            "source": state.event.source,
        },
        "price": (
            {
                "current_price_usd": evidence.price.current_price_usd,
                "change_1h_pct": evidence.price.change_1h_pct,
                "change_4h_pct": evidence.price.change_4h_pct,
                "change_24h_pct": evidence.price.change_24h_pct,
                "rsi_14": evidence.price.rsi_14,
                "ema_20_usd": evidence.price.ema_20_usd,
                "ema_50_usd": evidence.price.ema_50_usd,
                "atr_14_usd": evidence.price.atr_14_usd,
                "volume_24h_usd": evidence.price.volume_24h_usd,
                "quote_currency": evidence.price.quote_currency,
            }
            if evidence.price
            else None
        ),
        "liquidity": (
            {
                "venue": evidence.liquidity.venue,
                "market_type": evidence.liquidity.market_type.value,
                "spread_bps": evidence.liquidity.spread_bps,
                "estimated_slippage_pct": evidence.liquidity.estimated_slippage_pct,
                "available_liquidity_usd": evidence.liquidity.available_liquidity_usd,
                "volume_24h_usd": evidence.liquidity.volume_24h_usd,
                "order_book_imbalance": evidence.liquidity.order_book_imbalance,
            }
            if evidence.liquidity
            else None
        ),
        "onchain": (
            {
                "network": evidence.onchain.network,
                "sampled_transfer_count": evidence.onchain.sampled_transfer_count,
                "large_transfer_count": evidence.onchain.large_transfer_count,
                "large_transfer_volume_token": evidence.onchain.large_transfer_volume_token,
                "active_traders": evidence.onchain.active_traders,
                "whale_netflow_usd": evidence.onchain.whale_netflow_usd,
                "dex_buy_volume_usd": evidence.onchain.dex_buy_volume_usd,
            }
            if evidence.onchain
            else None
        ),
        "global_market": (
            {
                "regime": (
                    evidence.global_market.regime.value
                    if evidence.global_market.regime
                    else None
                ),
                "btc_price_usd": evidence.global_market.btc_price_usd,
                "btc_change_24h_pct": evidence.global_market.btc_change_24h_pct,
                "eth_change_24h_pct": evidence.global_market.eth_change_24h_pct,
                "total_market_cap_usd": evidence.global_market.total_market_cap_usd,
                "btc_dominance_pct": evidence.global_market.btc_dominance_pct,
                "market_volatility_pct": evidence.global_market.market_volatility_pct,
                "target_btc_correlation": evidence.global_market.target_btc_correlation,
                "correlation_sample_size": evidence.global_market.correlation_sample_size,
            }
            if evidence.global_market
            else None
        ),
    }


def _write_state(payload: Dict[str, Any]) -> None:
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(STATE_FILE)


def _audit(state, execution: Optional[ExecutionResult], mode: str) -> Dict[str, Any]:
    assert state.decision is not None
    payload = state.decision.to_hcs_payload()
    record = {
        "event": "TRADE_DECISION",
        "demo_mode": mode,
        "hcs_ready": True,
        "transport": "local-jsonl",
        "payload": payload,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with AUDIT_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    if execution is not None:
        with AUDIT_FILE.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "event": "TRADE_EXECUTION",
                        "demo_mode": mode,
                        "decision_id": state.decision.decision_id,
                        "status": execution.status,
                        "tx_id": execution.tx_id,
                        "message": execution.message,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    return record


async def _run(
    *,
    mode: str,
    scenario: str,
    news_id: str,
    execute: bool,
) -> int:
    started = datetime.now(timezone.utc)
    if mode == "live" and not news_id:
        print("live mode requires --news-id <EQN id>; use --mode hybrid for scripted news + live market data")
        return 2

    market: MarketIntelligence
    if mode == "mock":
        market = build_fixture_app()
    else:
        market = MarketIntelligence(settings=Settings.from_env())

    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(_portfolio(scenario))
        ),
        settings=AgentSettings(),
        memory=memory,
        executor=PaperExecutor() if execute else None,
    )

    _title(f"NewsAlpha demo | mode={mode.upper()} scenario={scenario.upper()}")
    print(f"  {DIM}news story is scripted; live mode uses real news + real market data{RESET}")
    print(f"  {DIM}started at {started.isoformat()}{RESET}")

    try:
        if mode == "live" and news_id:
            result = await agent.run_news_id(news_id, "HBAR", execute=execute)
        else:
            result = await agent.run(_event(scenario, news_id), "HBAR", execute=execute)
    finally:
        await market.close()

    state = result.state
    decision = result.decision

    _title("1. Agent trace")
    total = len(state.trace)
    for index, step in enumerate(state.trace, start=1):
        _print_stage(index, total, step.node, step.status, step.detail[:100])

    _title("2. Five dimensions")
    evidence = _evidence_summary(state)
    _line("data quality", f"{evidence.get('quality'):.2f}")
    _line("tool statuses", evidence.get("statuses"))
    if evidence.get("price"):
        p = evidence["price"]
        _line("price", f"${p['current_price_usd']} | 24h {p['change_24h_pct']}% | RSI {p['rsi_14']}")
    if evidence.get("liquidity"):
        l = evidence["liquidity"]
        _line("liquidity", f"{l['venue']} | spread {l['spread_bps']} bps | slip {l['estimated_slippage_pct']}%")
    if evidence.get("onchain"):
        o = evidence["onchain"]
        _line("onchain", f"{o['network']} | sampled {o['sampled_transfer_count']} | large {o['large_transfer_count']}")
    if evidence.get("global_market"):
        g = evidence["global_market"]
        _line("regime", f"{g['regime']} | BTC24h {g['btc_change_24h_pct']}% | vol {g['market_volatility_pct']}%")
        _line("BTC correlation", f"{g['target_btc_correlation']} (n={g['correlation_sample_size']})")

    if state.scores is not None:
        _title("3. Score breakdown")
        s = state.scores
        _line("news / price", f"{s.news:+.2f} / {s.price:+.2f}")
        _line("regime / onchain", f"{s.regime:+.2f} / {s.onchain:+.2f}")
        _line("portfolio fit", f"{s.portfolio_fit:+.2f}")
        _line("priced-in penalty", f"{s.priced_in_penalty:+.2f}")
        print(f"  {BOLD}TOTAL: {s.total:+.3f}{RESET}")

    color = ACTION_COLORS.get(decision.action.value, RESET)
    _title(f"4. SIGNAL: {color}{decision.action.value}{RESET}")
    _line("decision id", decision.decision_id)
    _line("confidence", f"{decision.confidence:.2f}")
    _line("size", f"${decision.size_usd:.2f} / {decision.size_asset:.4f} HBAR")
    _line("entry / TP / SL", f"{decision.entry_price_usd} / {decision.take_profit_pct} / {decision.stop_loss_pct}")
    _line("expected edge", f"{decision.expected_edge_bps} bps")
    _line("why", decision.why)
    if decision.counter_evidence:
        _line("counter evidence", "; ".join(decision.counter_evidence[:3]))

    audit = _audit(state, result.execution, mode)
    _title("5. HCS-ready audit")
    print(json.dumps(audit, ensure_ascii=False, indent=2, default=str))
    print(f"  {DIM}local JSONL: {AUDIT_FILE}{RESET}")
    print(f"  {DIM}next: submit payload to HCS before calling VaultExecutor{RESET}")

    if result.execution is not None:
        _title("6. Execution (paper)")
        print(json.dumps(result.execution.model_dump(mode="json"), ensure_ascii=False, indent=2))

    payload = {
        "mode": mode.upper(),
        "scenario": scenario.upper(),
        "started_at": started.isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "event": state.event.model_dump(mode="json"),
        "plan": state.plan.model_dump(mode="json") if state.plan else None,
        "evidence": evidence,
        "thesis": state.thesis.model_dump(mode="json") if state.thesis else None,
        "critique": state.critique.model_dump(mode="json") if state.critique else None,
        "scores": state.scores.model_dump(mode="json") if state.scores else None,
        "decision": decision.model_dump(mode="json"),
        "trace": [step.model_dump(mode="json") for step in state.trace],
        "audit": audit,
        "execution": result.execution.model_dump(mode="json") if result.execution else None,
    }
    _write_state(payload)
    _title("7. Dashboard state")
    print(f"  {DIM}{STATE_FILE}{RESET}")
    print(f"  open demo/dashboard.html via a local HTTP server to view it")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["mock", "hybrid", "live"], default="mock")
    parser.add_argument(
        "--scenario", choices=["buy", "hold", "reject", "sell"], default="buy"
    )
    parser.add_argument("--news-id", default="", help="EQN news id for live mode")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Use the paper executor and write an execution record",
    )
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(
            _run(
                mode=args.mode,
                scenario=args.scenario,
                news_id=args.news_id,
                execute=args.execute,
            )
        )
    )


if __name__ == "__main__":
    main()
