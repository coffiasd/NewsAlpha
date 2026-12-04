from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from agent.errors import AgentError
from agent.hcs import HcsConfig, HcsReceipt, HcsRecorder
from agent.schemas import (
    AgentResult,
    AgentState,
    Decision,
    ExecutionResult,
    NewsEvent,
    SignalAction,
)
from agent.signals import mock_buy_signal


class FakeHcsBackend:
    def __init__(self) -> None:
        self.messages = []
        self.sequence = 0

    def create_topic(self, memo: str) -> HcsReceipt:
        return HcsReceipt(
            topic_id="0.0.9001",
            sequence_number=None,
            transaction_id="0.0.1@1.1",
            status=22,
            hashscan_url="https://hashscan.io/testnet/topic/0.0.9001",
        )

    def submit(self, topic_id: str, message: str) -> HcsReceipt:
        self.sequence += 1
        self.messages.append((topic_id, message))
        return HcsReceipt(
            topic_id=topic_id,
            sequence_number=self.sequence,
            transaction_id=f"0.0.1@{self.sequence}",
            status=22,
            message_bytes=len(message.encode()),
        )


def _decision(action=SignalAction.BUY) -> Decision:
    return Decision(
        decision_id="dec_hcs_001",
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


def _result(action=SignalAction.BUY) -> AgentResult:
    event = NewsEvent(
        news_id="news_hcs",
        title="HCS test",
        source="test",
        published_at=datetime.now(timezone.utc),
    )
    return AgentResult(
        decision=_decision(action),
        state=AgentState(event=event, asset="HBAR"),
        execution=ExecutionResult(status="paper_filled", tx_id="paper_1", message="ok"),
    )


def test_create_topic_updates_config() -> None:
    backend = FakeHcsBackend()
    recorder = HcsRecorder(HcsConfig(account_id="0.0.1", private_key="key"), backend)
    receipt = recorder.create_topic()
    assert receipt.topic_id == "0.0.9001"
    assert recorder.config.topic_id == "0.0.9001"


def test_record_trade_writes_one_message() -> None:
    backend = FakeHcsBackend()
    recorder = HcsRecorder(
        HcsConfig(account_id="0.0.1", private_key="key", topic_id="0.0.9001"),
        backend,
    )
    receipt = recorder.record_trade(
        _decision(),
        _result().execution,
        signal=mock_buy_signal(),
        amount_out_units=100,
    )

    assert receipt.sequence_number == 1
    assert len(backend.messages) == 1
    payload = json.loads(backend.messages[0][1])
    assert payload["event"] == "TRADE_EXECUTED"
    assert payload["schema"] == "newsalpha.trade.v1"
    assert payload["decision_id"] == "dec_hcs_001"
    assert payload["execution"]["status"] == "paper_filled"
    assert payload["execution"]["amount_out_units"] == 100
    assert payload["signal"]["decision_hash"] == mock_buy_signal().decision_hash
    assert len(backend.messages[0][1].encode()) <= 1024


def test_record_result_writes_one_message() -> None:
    backend = FakeHcsBackend()
    recorder = HcsRecorder(
        HcsConfig(account_id="0.0.1", private_key="key", topic_id="0.0.9001"),
        backend,
    )
    receipts = recorder.record_result(_result(), tx_id="paper_1")
    assert set(receipts) == {"trade"}
    assert len(backend.messages) == 1
    assert json.loads(backend.messages[0][1])["event"] == "TRADE_EXECUTED"


def test_missing_topic_raises() -> None:
    recorder = HcsRecorder(
        HcsConfig(account_id="0.0.1", private_key="key"),
        FakeHcsBackend(),
    )
    with pytest.raises(AgentError) as exc_info:
        recorder.record_trade(_decision(), _result().execution)
    assert exc_info.value.code == "hcs_topic_missing"


def test_missing_credentials_raises() -> None:
    config = HcsConfig(account_id=None, private_key=None, topic_id="0.0.9001")
    with pytest.raises(AgentError) as exc_info:
        config.require_credentials()
    assert exc_info.value.code == "hcs_credentials_missing"
