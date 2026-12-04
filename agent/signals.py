"""Fixed-format trade signal for NewsAlphaVault.buy / sell.

Agent decision -> VaultTradeSignal -> Vault call arguments.

The signal is intentionally explicit about token units and the audit hash so
the executor does not have to reinterpret a free-form Decision.
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field

from .schemas import AgentResult, Decision, SignalAction

# Testnet addresses (see contract/README.md).
TESTNET_USDC = "0x0000000000000000000000000000000000001549"
TESTNET_WHBAR = "0x0000000000000000000000000000000000003aD2"

BUY_DECISION_HASH = "0xe0f5ad20e1e628fe7bc414385001d466061decd99562885b989bc2895c81edc3"
SELL_DECISION_HASH = "0xb3fe13d6c783e1234657a2389ca26dbd6b655328998399e43bc1048c454a4c7b"


class VaultSignalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_symbol: str = "USDC"
    quote_address: str = TESTNET_USDC
    quote_decimals: int = 6
    asset_symbol: str = "HBAR"
    asset_address: str = TESTNET_WHBAR
    asset_decimals: int = 8


class VaultTradeSignal(BaseModel):
    """Stable JSON contract between the agent and the executor."""

    model_config = ConfigDict(extra="forbid")

    version: str = "1.0"
    decision_id: str
    decision_hash: str
    asset: str
    action: SignalAction
    token_in: str
    token_out: str
    amount_in_units: int = Field(gt=0)
    min_amount_out_units: int = Field(gt=0)
    deadline: int
    size_usd: float
    entry_price_usd: Optional[float] = None
    take_profit_pct: Optional[float] = None
    stop_loss_pct: Optional[float] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def vault_call(self) -> Dict[str, Any]:
        """Arguments for NewsAlphaVault.buy/sell."""

        if self.action == SignalAction.BUY:
            function = "buy"
        elif self.action == SignalAction.SELL:
            function = "sell"
        else:
            raise ValueError(f"not an executable vault action: {self.action.value}")

        return {
            "function": function,
            "asset": self.asset,
            "amount_in_units": self.amount_in_units,
            "min_amount_out_units": self.min_amount_out_units,
            "deadline": self.deadline,
            "decision_hash": self.decision_hash,
        }

    def call_args(self) -> list:
        """Python/web3/cast-friendly positional arguments."""

        call = self.vault_call()
        return [
            call["asset"],
            call["amount_in_units"],
            call["min_amount_out_units"],
            call["deadline"],
            call["decision_hash"],
        ]

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)

    @classmethod
    def from_agent_result(
        cls,
        result: AgentResult,
        *,
        config: Optional[VaultSignalConfig] = None,
        min_amount_out_units: int,
        deadline_seconds: int = 300,
    ) -> "VaultTradeSignal":
        return cls.from_decision(
            result.decision,
            config=config,
            min_amount_out_units=min_amount_out_units,
            deadline_seconds=deadline_seconds,
        )

    @classmethod
    def from_decision(
        cls,
        decision: Decision,
        *,
        config: Optional[VaultSignalConfig] = None,
        min_amount_out_units: int,
        deadline_seconds: int = 300,
    ) -> "VaultTradeSignal":
        config = config or VaultSignalConfig()

        if decision.action == SignalAction.BUY:
            amount_in = round(decision.size_usd * 10**config.quote_decimals)
            token_in = config.quote_symbol
            token_out = config.asset_symbol
        elif decision.action == SignalAction.SELL:
            amount_in = round(decision.size_asset * 10**config.asset_decimals)
            token_in = config.asset_symbol
            token_out = config.quote_symbol
        else:
            raise ValueError(
                f"decision {decision.decision_id} is {decision.action.value}, not BUY/SELL"
            )

        if amount_in <= 0:
            raise ValueError("amount_in_units must be positive")
        if min_amount_out_units <= 0:
            raise ValueError("min_amount_out_units must be positive")

        return cls(
            decision_id=decision.decision_id,
            decision_hash="0x" + hashlib.sha256(decision.decision_id.encode()).hexdigest(),
            asset=config.asset_address,
            action=decision.action,
            token_in=token_in,
            token_out=token_out,
            amount_in_units=amount_in,
            min_amount_out_units=min_amount_out_units,
            deadline=int(time.time()) + deadline_seconds,
            size_usd=decision.size_usd,
            entry_price_usd=decision.entry_price_usd,
            take_profit_pct=decision.take_profit_pct,
            stop_loss_pct=decision.stop_loss_pct,
        )


def mock_buy_signal(
    *,
    config: Optional[VaultSignalConfig] = None,
    deadline_seconds: int = 300,
) -> VaultTradeSignal:
    """Fixed 1 USDC mock BUY used by the testnet fork test."""

    config = config or VaultSignalConfig()
    return VaultTradeSignal(
        decision_id="mock_buy_001",
        decision_hash=BUY_DECISION_HASH,
        asset=config.asset_address,
        action=SignalAction.BUY,
        token_in=config.quote_symbol,
        token_out=config.asset_symbol,
        amount_in_units=1_000_000,  # 1 USDC
        min_amount_out_units=1,
        deadline=int(time.time()) + deadline_seconds,
        size_usd=1.0,
        entry_price_usd=0.05,
        take_profit_pct=5.0,
        stop_loss_pct=2.5,
    )


def mock_sell_signal(
    *,
    config: Optional[VaultSignalConfig] = None,
    deadline_seconds: int = 300,
) -> VaultTradeSignal:
    """Fixed 1 WHBAR mock SELL used by the testnet fork test."""

    config = config or VaultSignalConfig()
    return VaultTradeSignal(
        decision_id="mock_sell_001",
        decision_hash=SELL_DECISION_HASH,
        asset=config.asset_address,
        action=SignalAction.SELL,
        token_in=config.asset_symbol,
        token_out=config.quote_symbol,
        amount_in_units=1_000_000_00,  # 1 WHBAR (8 decimals)
        min_amount_out_units=1,
        deadline=int(time.time()) + deadline_seconds,
        size_usd=0.05,
        entry_price_usd=0.05,
        take_profit_pct=5.0,
        stop_loss_pct=2.5,
    )


def main() -> None:
    """Print the fixed mock signals as JSON."""

    print("MOCK BUY")
    print(mock_buy_signal().to_json())
    print("\nMOCK SELL")
    print(mock_sell_signal().to_json())


if __name__ == "__main__":
    main()
