"""Real Hedera testnet executor for NewsAlphaVault.

Signs and sends `buy()` / `sell()` with the Foundry `cast` CLI so the project
does not need web3.py. The vault address, RPC and bot key come from env.

Hedera note: 1 tinybar = 1e10 wei. HBAR values passed to the EVM must use wei,
while token amounts use the token's own smallest unit (WHBAR 8 decimals,
USDC 6 decimals).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path
from typing import Optional

from Crypto.Hash import keccak

from .schemas import Decision, ExecutionResult, SignalAction

CAST = shutil.which("cast") or str(Path.home() / ".foundry" / "bin" / "cast")


def _keccak_hex(value: str) -> str:
    digest = keccak.new(digest_bits=256, data=value.encode("utf-8")).hexdigest()
    return "0x" + digest


class CastVaultExecutor:
    """Calls NewsAlphaVault.buy/sell as the configured bot key."""

    def __init__(
        self,
        *,
        vault: str,
        trade_asset: str,
        quote_token: str,
        asset_decimals: int = 8,
        quote_decimals: int = 6,
        rpc_url: Optional[str] = None,
        private_key: Optional[str] = None,
        gas_limit: int = 3_000_000,
        min_amount_out_units: int = 1,
        deadline_seconds: int = 120,
    ) -> None:
        self.vault = vault
        self.trade_asset = trade_asset
        self.quote_token = quote_token
        self.asset_decimals = asset_decimals
        self.quote_decimals = quote_decimals
        self.rpc_url = rpc_url or os.getenv("HEDERA_RPC_URL", "https://testnet.hashio.io/api")
        self.private_key = private_key or os.getenv("HEDERA_PRIVATE_KEY")
        self.gas_limit = gas_limit
        self.min_amount_out_units = min_amount_out_units
        self.deadline_seconds = deadline_seconds
        if not self.private_key:
            raise ValueError("HEDERA_PRIVATE_KEY is required for CastVaultExecutor")

    @classmethod
    def from_env(cls) -> "CastVaultExecutor":
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass
        return cls(
            vault=os.environ["VAULT_ADDRESS"],
            trade_asset=os.getenv(
                "TRADE_TOKEN", "0x0000000000000000000000000000000000003aD2"
            ),
            quote_token=os.getenv(
                "QUOTE_TOKEN", "0x0000000000000000000000000000000000001549"
            ),
            asset_decimals=int(os.getenv("TRADE_TOKEN_DECIMALS", "8")),
            quote_decimals=int(os.getenv("QUOTE_TOKEN_DECIMALS", "6")),
            min_amount_out_units=int(os.getenv("MIN_AMOUNT_OUT_UNITS", "1")),
        )

    async def _run(self, *args: str) -> str:
        proc = await asyncio.create_subprocess_exec(
            CAST,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(
                f"cast failed ({proc.returncode}): {stderr.decode()[:400] or stdout.decode()[:400]}"
            )
        return stdout.decode()

    async def balance_of(self, token: str) -> int:
        return await self._balance(token, self.vault)

    async def _balance(self, token: str, owner: str) -> int:
        out = await self._run(
            "call",
            token,
            "balanceOf(address)(uint256)",
            owner,
            "--rpc-url",
            self.rpc_url,
        )
        return int(out.strip().split()[0])

    async def execute(self, decision: Decision) -> ExecutionResult:
        if decision.action not in {SignalAction.BUY, SignalAction.SELL}:
            return ExecutionResult(status="skipped", message="not an actionable signal")

        if decision.action == SignalAction.SELL:
            amount_in = int(round(decision.size_asset * 10**self.asset_decimals))
            out_token = self.quote_token
        else:
            amount_in = int(round(decision.size_usd * 10**self.quote_decimals))
            out_token = self.trade_asset

        if amount_in <= 0:
            return ExecutionResult(status="skipped", message="mapped amount is zero")

        deadline = int(time.time()) + self.deadline_seconds
        decision_hash = _keccak_hex(decision.decision_id)
        before = await self._balance(out_token, self.vault)

        signature = (
            "sell(address,uint256,uint256,uint256,bytes32)"
            if decision.action == SignalAction.SELL
            else "buy(address,uint256,uint256,uint256,bytes32)"
        )
        raw = await self._run(
            "send",
            self.vault,
            signature,
            self.trade_asset,
            str(amount_in),
            str(self.min_amount_out_units),
            str(deadline),
            decision_hash,
            "--private-key",
            self.private_key,
            "--rpc-url",
            self.rpc_url,
            "--gas-limit",
            str(self.gas_limit),
            "--json",
        )
        receipt = json.loads(raw)
        tx_hash = receipt.get("transactionHash")
        status = receipt.get("status")
        if status not in ("0x1", 1, True):
            return ExecutionResult(
                status="failed",
                tx_id=tx_hash,
                message=f"vault tx reverted (status={status})",
            )

        after = await self._balance(out_token, self.vault)
        amount_out = max(0, after - before)
        return ExecutionResult(
            status="filled",
            tx_id=tx_hash,
            message=(
                f"vault.{decision.action.value.lower()} "
                f"amount_in={amount_in} amount_out={amount_out}"
            ),
        )
