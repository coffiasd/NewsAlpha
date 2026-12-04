"""Execution boundary.

The agent only emits a Decision. A separate executor (vault contract client)
can consume it later. Nothing in this module signs or sends transactions.
"""

from __future__ import annotations

from typing import Protocol

from .schemas import Decision, ExecutionResult


class Executor(Protocol):
    async def execute(self, decision: Decision) -> ExecutionResult:  # pragma: no cover
        ...


class NullExecutor:
    """Default executor: records nothing on-chain."""

    async def execute(self, decision: Decision) -> ExecutionResult:
        return ExecutionResult(
            status="skipped",
            message="execution disabled; signal is ready for an external executor",
        )


class LoggingExecutor:
    """Useful for demos: returns the signal without touching the network."""

    async def execute(self, decision: Decision) -> ExecutionResult:
        return ExecutionResult(
            status="logged",
            message=(
                f"{decision.action.value} {decision.asset} "
                f"size_usd={decision.size_usd:.2f} decision_id={decision.decision_id}"
            ),
        )
