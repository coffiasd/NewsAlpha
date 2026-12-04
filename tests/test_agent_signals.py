from __future__ import annotations

from datetime import datetime, timezone

import pytest

from agent.schemas import Decision, SignalAction
from agent.signals import (
    BUY_DECISION_HASH,
    SELL_DECISION_HASH,
    VaultTradeSignal,
    mock_buy_signal,
    mock_sell_signal,
)


def _decision(action: SignalAction = SignalAction.BUY) -> Decision:
    return Decision(
        decision_id="dec_signal_001",
        asset="HBAR",
        action=action,
        score=0.5,
        confidence=0.8,
        size_usd=5.0,
        size_asset=100.0,
        entry_price_usd=0.05,
        stop_loss_pct=2.5,
        take_profit_pct=5.0,
        valid_until=datetime.now(timezone.utc),
    )


def test_mock_buy_signal_is_fixed_and_callable() -> None:
    signal = mock_buy_signal()
    assert signal.decision_id == "mock_buy_001"
    assert signal.decision_hash == BUY_DECISION_HASH
    assert signal.action == SignalAction.BUY
    assert signal.amount_in_units == 1_000_000
    assert signal.min_amount_out_units == 1

    call = signal.vault_call()
    assert call["function"] == "buy"
    assert call["amount_in_units"] == 1_000_000
    assert len(signal.call_args()) == 5


def test_mock_sell_signal_is_fixed_and_callable() -> None:
    signal = mock_sell_signal()
    assert signal.decision_id == "mock_sell_001"
    assert signal.decision_hash == SELL_DECISION_HASH
    assert signal.action == SignalAction.SELL
    assert signal.amount_in_units == 100_000_000
    assert signal.vault_call()["function"] == "sell"


def test_decision_to_signal_buy_and_sell() -> None:
    buy = VaultTradeSignal.from_decision(
        _decision(SignalAction.BUY), min_amount_out_units=90_000_000
    )
    assert buy.token_in == "USDC"
    assert buy.token_out == "HBAR"
    assert buy.amount_in_units == 5_000_000  # 5 USDC, 6 decimals
    assert buy.call_args()[0].lower().endswith("3ad2")

    sell = VaultTradeSignal.from_decision(
        _decision(SignalAction.SELL), min_amount_out_units=4_000_000
    )
    assert sell.token_in == "HBAR"
    assert sell.token_out == "USDC"
    assert sell.amount_in_units == 10_000_000_000  # 100 WHBAR, 8 decimals


def test_hold_cannot_be_executed() -> None:
    with pytest.raises(ValueError):
        VaultTradeSignal.from_decision(
            _decision(SignalAction.HOLD), min_amount_out_units=1
        )
    with pytest.raises(ValueError):
        mock_buy_signal().model_copy(update={"action": SignalAction.HOLD}).vault_call()


def test_agent_result_to_vault_signal() -> None:
    from agent.schemas import AgentResult, AgentState, NewsEvent

    event = NewsEvent(
        news_id="mock",
        title="mock",
        source="test",
        published_at=datetime.now(timezone.utc),
        related_tokens=["HBAR"],
    )
    result = AgentResult(
        decision=_decision(SignalAction.BUY),
        state=AgentState(event=event, asset="HBAR"),
    )
    signal = result.to_vault_signal(min_amount_out_units=1)
    assert signal.action == SignalAction.BUY
    assert signal.vault_call()["function"] == "buy"
