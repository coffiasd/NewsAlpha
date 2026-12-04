from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from agent.analyst import LLMAnalyst
from agent.config import AgentSettings
from agent.memory import DecisionMemory
from agent.graph import TradingAgent
from agent.portfolio import PortfolioService, StaticPortfolioProvider
from agent.schemas import NewsEvent, PortfolioSnapshot, SignalAction
from market_intelligence.fixtures import build_fixture_app
from market_intelligence.http.client import HttpClient


def _event() -> NewsEvent:
    return NewsEvent(
        news_id="eqn_fixture_1",
        title="HBAR ecosystem partnership announced",
        content="A new HBAR ecosystem partnership was announced.",
        source="fixture_news",
        published_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        event_type="partnership",
        related_tokens=["HBAR"],
    )


def _portfolio() -> PortfolioSnapshot:
    return PortfolioSnapshot(
        source="fixture_vault",
        equity_usd=300.0,
        cash_usd=300.0,
        positions=[],
        daily_remaining_usd=50.0,
        max_trade_usd=5.0,
        max_open_positions=3,
    )


def _thesis_json() -> str:
    return json.dumps(
        {
            "asset": "HBAR",
            "direction": "bullish",
            "impact": "high",
            "confidence": 0.82,
            "novelty": "new",
            "priced_in_probability": 0.2,
            "expected_move_pct": 3.0,
            "horizon": "hours",
            "evidence": [
                {"source": "news", "ref": "eqn_fixture_1", "fact": "partnership"}
            ],
            "counter_evidence": [],
            "invalidation": "HBAR loses EMA20",
            "reasoning": "New partnership with positive price confirmation.",
            "data_gaps": [],
        }
    )


@pytest.mark.asyncio
async def test_llm_analyst_drives_signal() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": _thesis_json()}}]},
        )

    http = HttpClient(transport=httpx.MockTransport(handler))
    settings = AgentSettings(
        llm_enabled=True,
        llm_api_key="test-key",
        llm_base_url="https://llm.invalid/v1",
    )
    analyst = LLMAnalyst(settings, http)
    market = build_fixture_app()
    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(_portfolio())
        ),
        settings=settings,
        memory=memory,
        analyst=analyst,
    )
    try:
        result = await agent.run(_event(), asset="HBAR")
    finally:
        await market.close()
        memory.close()
        await http.close()

    assert calls and calls[0].endswith("/chat/completions")
    assert result.decision.action == SignalAction.BUY
    assert result.state.thesis is not None
    assert result.state.thesis.reasoning.startswith("New partnership")
    assert any(step.node == "analyze" and step.status == "ok" for step in result.state.trace)


@pytest.mark.asyncio
async def test_llm_failure_falls_back_to_rules() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "not json"}}]}
        )

    http = HttpClient(transport=httpx.MockTransport(handler))
    settings = AgentSettings(
        llm_enabled=True,
        llm_api_key="test-key",
        llm_base_url="https://llm.invalid/v1",
    )
    analyst = LLMAnalyst(settings, http)
    market = build_fixture_app()
    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(_portfolio())
        ),
        settings=settings,
        memory=memory,
        analyst=analyst,
    )
    try:
        result = await agent.run(_event(), asset="HBAR")
    finally:
        await market.close()
        memory.close()
        await http.close()

    assert result.decision.action in {SignalAction.BUY, SignalAction.HOLD}
    assert any(step.node == "analyze" and step.status == "fallback" for step in result.state.trace)
