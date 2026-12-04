from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from agent.hcs import HcsConfig, HcsRecorder
from agent.schemas import Decision, ExecutionResult, SignalAction

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_HCS_LIVE") != "1"
    or not os.getenv("HEDERA_ACCOUNT_ID")
    or not (os.getenv("HEDERA_PRIVATE_KEY") or os.getenv("PRIVATE_KEY")),
    reason="set RUN_HCS_LIVE=1 and HEDERA_ACCOUNT_ID/HEDERA_PRIVATE_KEY",
)


def test_live_hcs_create_topic_and_record_trade() -> None:
    recorder = HcsRecorder(HcsConfig.from_env())
    try:
        topic = recorder.create_topic("NewsAlpha live test")
        assert topic.topic_id.startswith("0.0.")

        decision = Decision(
            decision_id="dec_live_hcs",
            asset="HBAR",
            action=SignalAction.BUY,
            score=0.5,
            confidence=0.8,
            size_usd=1.0,
            size_asset=20.0,
            entry_price_usd=0.05,
            valid_until=datetime.now(timezone.utc),
        )
        receipt = recorder.record_trade(
            decision,
            ExecutionResult(status="paper_filled", tx_id="paper_live_hcs", message="test"),
            tx_id="paper_live_hcs",
            amount_out_units=123,
        )
        assert receipt.sequence_number == 1
        assert receipt.message_bytes is not None
        assert receipt.message_bytes <= 1024
    finally:
        recorder.close()
