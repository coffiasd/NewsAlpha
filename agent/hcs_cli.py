#!/usr/bin/env python3
"""HCS audit CLI.

Commands:
  create-topic   create an HCS topic and optionally write HCS_TOPIC_ID to .env
  record-demo    run the deterministic BUY agent and submit one TRADE_EXECUTED message

Examples:
  python -m agent.hcs_cli create-topic --write-env
  python -m agent.hcs_cli record-demo --scenario buy
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Optional

from market_intelligence.fixtures import build_fixture_app

from .config import AgentSettings
from .errors import AgentError
from .executor import ExecutionResult
from .graph import TradingAgent
from .hcs import HcsConfig, HcsRecorder
from .memory import DecisionMemory
from .portfolio import PortfolioService, StaticPortfolioProvider
from .schemas import NewsEvent, PortfolioSnapshot

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"


class PaperExecutor:
    async def execute(self, decision) -> ExecutionResult:
        return ExecutionResult(
            status="paper_filled",
            tx_id=f"paper_{decision.decision_id}",
            message="HCS demo paper execution",
        )


def _write_topic_env(topic_id: str) -> None:
    lines = []
    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    replaced = False
    for index, line in enumerate(lines):
        if line.startswith("HCS_TOPIC_ID="):
            lines[index] = f"HCS_TOPIC_ID={topic_id}"
            replaced = True
            break
    if not replaced:
        lines.append(f"HCS_TOPIC_ID={topic_id}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def create_topic(write_env: bool = False, memo: str = "NewsAlpha audit trail") -> dict:
    recorder = HcsRecorder(HcsConfig.from_env())
    try:
        receipt = recorder.create_topic(memo)
        if write_env:
            _write_topic_env(receipt.topic_id)
        return receipt.model_dump(mode="json")
    finally:
        recorder.close()


def _event() -> NewsEvent:
    from datetime import datetime, timezone

    return NewsEvent(
        news_id="hcs_demo_buy",
        title="HBAR ecosystem partnership announced",
        content="HCS demo event",
        source="demo",
        published_at=datetime.now(timezone.utc),
        event_type="partnership",
        related_tokens=["HBAR"],
    )


async def record_demo(scenario: str = "buy") -> dict:
    config = HcsConfig.from_env()
    config.require_credentials()
    config.require_topic()

    market = build_fixture_app()
    memory = DecisionMemory(":memory:")
    recorder = HcsRecorder(config)
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(
                PortfolioSnapshot(
                    source="hcs_demo",
                    equity_usd=300.0,
                    cash_usd=300.0,
                    positions=[],
                    daily_remaining_usd=50.0,
                    max_trade_usd=5.0,
                )
            )
        ),
        settings=AgentSettings(),
        memory=memory,
        executor=PaperExecutor(),
        audit_sink=recorder,
    )
    try:
        result = await agent.run(_event(), "HBAR", execute=True)
        return {
            "decision": result.decision.model_dump(mode="json"),
            "execution": result.execution.model_dump(mode="json")
            if result.execution
            else None,
            "hcs": result.audit,
        }
    finally:
        recorder.close()
        memory.close()
        await market.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create-topic")
    create.add_argument("--write-env", action="store_true")
    create.add_argument("--memo", default="NewsAlpha audit trail")

    record = sub.add_parser("record-demo")
    record.add_argument("--scenario", choices=["buy"], default="buy")

    args = parser.parse_args()
    try:
        if args.command == "create-topic":
            result = create_topic(args.write_env, args.memo)
        else:
            result = asyncio.run(record_demo(args.scenario))
    except AgentError as exc:
        print(json.dumps({"error": exc.code, "message": exc.message}, indent=2))
        raise SystemExit(2)
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}, indent=2))
        raise SystemExit(1)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
