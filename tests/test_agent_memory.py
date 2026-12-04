from __future__ import annotations

from datetime import datetime, timezone

from agent.memory import DecisionMemory
from agent.schemas import Decision, SignalAction


def _decision(action: SignalAction = SignalAction.BUY) -> Decision:
    return Decision(
        decision_id=f"dec_{action.value.lower()}",
        asset="HBAR",
        action=action,
        score=0.4,
        confidence=0.7,
        size_usd=5.0,
        size_asset=45.0,
        valid_until=datetime.now(timezone.utc),
    )


def test_memory_record_and_cooldown() -> None:
    memory = DecisionMemory(":memory:")
    event = type("Event", (), {"news_id": "eqn_1"})()
    memory.record(_decision(), event)

    recent = memory.recent("HBAR")
    assert len(recent) == 1
    assert recent[0]["action"] == "BUY"
    assert memory.in_cooldown("HBAR", 300) is True
    assert memory.in_cooldown("HBAR", 0) is False

    memory.record(_decision(SignalAction.HOLD), event)
    # A HOLD does not clear an earlier actionable trade cooldown.
    assert memory.in_cooldown("HBAR", 300) is True
    memory.close()


def test_memory_outcome_backfill() -> None:
    memory = DecisionMemory(":memory:")
    memory.record_outcome("dec_buy", "1h", 1.25)
    row = memory._connection.execute(
        "SELECT pnl_pct FROM outcomes WHERE decision_id = ?", ("dec_buy",)
    ).fetchone()
    assert row["pnl_pct"] == 1.25
    memory.close()
