"""SaucerSwap V2 liquidity provider.

Data path:
1. GET /v2/pools from the SaucerSwap REST API (free, no key).
2. Select the deepest legitimate target/quote pool.
3. For a requested trade size, quote QuoterV2 through Hedera JSON-RPC
   (eth_call). The quote is a real AMM quote, not a TVL-based guess.

This is intentionally AMM-only: no bid/ask order book is invented.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from .models import (
    AMMSnapshot,
    LiquiditySnapshot,
    MarketType,
    SwapQuote,
)
from .provider import LiquidityProvider

# quoteExactInput(bytes,uint256)
QUOTE_EXACT_INPUT_SELECTOR = "cdca1753"


def hedera_id_to_evm(value: str) -> str:
    text = value.strip()
    if text.startswith("0x"):
        return text
    try:
        number = int(text.rsplit(".", 1)[-1])
    except (TypeError, ValueError) as exc:
        raise ProviderError("invalid_contract_id", f"invalid Hedera ID: {value}") from exc
    return "0x" + f"{number:040x}"


def _address_bytes(value: str) -> bytes:
    evm = hedera_id_to_evm(value)
    return bytes.fromhex(evm[2:])


def encode_quote_exact_input(path: bytes, amount_in: int) -> str:
    """ABI-encode quoteExactInput(bytes path, uint256 amountIn)."""

    head = (64).to_bytes(32, "big") + int(amount_in).to_bytes(32, "big")
    padded_length = ((len(path) + 31) // 32) * 32
    tail = (
        len(path).to_bytes(32, "big")
        + path
        + b"\x00" * (padded_length - len(path))
    )
    return "0x" + QUOTE_EXACT_INPUT_SELECTOR + (head + tail).hex()


def decode_uint256(result: Any) -> int:
    if not isinstance(result, str) or not result.startswith("0x"):
        raise ProviderError("invalid_quote_response", "RPC result was not a hex string")
    body = result[2:]
    if len(body) < 64:
        raise ProviderError("invalid_quote_response", "RPC result was too short")
    return int(body[:64], 16)


def _pool_liquidity(pool: Dict[str, Any]) -> int:
    try:
        return int(pool.get("liquidity") or 0)
    except (TypeError, ValueError):
        return 0


def _token_ids(pool: Dict[str, Any]) -> set:
    return {
        str(pool.get("tokenA", {}).get("id", "")),
        str(pool.get("tokenB", {}).get("id", "")),
    }


class SaucerSwapLiquidityProvider(LiquidityProvider):
    name = "saucerswap_v2"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.base_url = settings.saucerswap_api_url.rstrip("/")
        self.rpc_url = settings.hedera_rpc_url.rstrip("/")
        self.quoter = hedera_id_to_evm(settings.saucerswap_quoter_contract_id)
        self.venue = (
            "saucerswap_v2_testnet"
            if "test" in self.base_url.lower()
            else "saucerswap_v2_mainnet"
        )

    async def get_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float],
        venue: Optional[str],
    ) -> LiquiditySnapshot:
        target = token.strip().upper()
        if not target:
            raise ProviderError("invalid_token", "token is required", source=self.name)

        pools = await self.http.get_json(
            f"{self.base_url}/v2/pools", source=self.name
        )
        if not isinstance(pools, list) or not pools:
            raise ProviderError(
                "no_data", "SaucerSwap returned no pools", source=self.name
            )

        pool = self._select_pool(pools, target)
        if pool is None:
            raise ProviderError(
                "no_data",
                f"no legitimate SaucerSwap pool found for {target}/USDC",
                source=self.name,
            )

        target_side, quote_side = self._sides(pool, target)
        quote_symbol = str(quote_side.get("symbol") or "USDC").upper()
        target_decimals = int(target_side.get("decimals") or 0)
        quote_decimals = int(quote_side.get("decimals") or 0)
        target_price = float(target_side.get("priceUsd") or 0.0)
        target_reserve = self._reserve(pool, target_side, target_decimals)
        quote_reserve = self._reserve(pool, quote_side, quote_decimals)

        if target_price <= 0:
            raise ProviderError(
                "no_data",
                f"SaucerSwap pool has no usable USD price for {target}",
                source=self.name,
            )

        # Stable quote side is ~$1; using the testnet token's priceUsd can be
        # noisy, so value both sides using the target price for a balanced pool.
        tvl_usd = target_reserve * target_price * 2.0
        fee = int(pool.get("fee") or 3000)
        quote = None

        if trade_size_usd is not None and trade_size_usd > 0:
            quote = await self._quote(
                pool=pool,
                target_side=target_side,
                quote_side=quote_side,
                target_decimals=target_decimals,
                quote_decimals=quote_decimals,
                target_price=target_price,
                trade_size_usd=trade_size_usd,
            )

        return LiquiditySnapshot(
            venue=self.venue,
            pair=f"{target}/{quote_symbol}",
            market_type=MarketType.AMM,
            timestamp=datetime.now(timezone.utc),
            pool=AMMSnapshot(
                token_in=target,
                token_out=quote_symbol,
                reserve_in=target_reserve,
                reserve_out=quote_reserve,
                fee_bps=fee / 100.0,
                token_in_price_usd=target_price,
                tvl_usd=tvl_usd,
                volume_24h_usd=None,
                liquidity_change_24h_pct=None,
            ),
            quote=quote,
            trade_size_usd=trade_size_usd,
            available_liquidity_usd=tvl_usd,
            volume_24h_usd=None,
            buy_volume_24h_usd=None,
            sell_volume_24h_usd=None,
            liquidity_change_24h_pct=None,
        )

    def _select_pool(self, pools: List[Dict[str, Any]], target: str) -> Optional[Dict[str, Any]]:
        target_aliases = {"HBAR", "WHBAR"} if target in {"HBAR", "WHBAR"} else {target}
        candidates = []
        for pool in pools:
            token_a = pool.get("tokenA") or {}
            token_b = pool.get("tokenB") or {}
            symbol_a = str(token_a.get("symbol", "")).upper()
            symbol_b = str(token_b.get("symbol", "")).upper()
            if not (
                (symbol_a in target_aliases and symbol_b in {"USDC", "USDT"})
                or (symbol_b in target_aliases and symbol_a in {"USDC", "USDT"})
            ):
                continue
            # Avoid testnet bait pools / deprecated tokens with fake names.
            if token_a.get("dueDiligenceComplete") != 1 or token_b.get("dueDiligenceComplete") != 1:
                continue
            candidates.append(pool)

        if not candidates:
            return None

        candidates.sort(
            key=lambda item: (
                1 if item.get("inTopPools") else 0,
                _pool_liquidity(item),
            ),
            reverse=True,
        )
        return candidates[0]

    @staticmethod
    def _sides(pool: Dict[str, Any], target: str):
        token_a = pool["tokenA"]
        token_b = pool["tokenB"]
        symbol_a = str(token_a.get("symbol", "")).upper()
        target_aliases = {"HBAR", "WHBAR"} if target in {"HBAR", "WHBAR"} else {target}
        if symbol_a in target_aliases:
            return token_a, token_b
        return token_b, token_a

    @staticmethod
    def _reserve(pool: Dict[str, Any], token: Dict[str, Any], decimals: int) -> float:
        field = "amountA" if pool.get("tokenA", {}).get("id") == token.get("id") else "amountB"
        raw = float(pool.get(field) or 0)
        return raw / (10**decimals) if decimals > 0 else raw

    async def _quote(
        self,
        *,
        pool: Dict[str, Any],
        target_side: Dict[str, Any],
        quote_side: Dict[str, Any],
        target_decimals: int,
        quote_decimals: int,
        target_price: float,
        trade_size_usd: float,
    ) -> Optional[SwapQuote]:
        amount_in_target = trade_size_usd / target_price
        amount_in_base = int(amount_in_target * (10**target_decimals))
        if amount_in_base <= 0:
            return None

        path = (
            _address_bytes(str(target_side["id"]))
            + int(pool.get("fee") or 3000).to_bytes(3, "big")
            + _address_bytes(str(quote_side["id"]))
        )
        data = encode_quote_exact_input(path, amount_in_base)

        try:
            response = await self.http.post_json(
                self.rpc_url,
                json_body={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_call",
                    "params": [{"to": self.quoter, "data": data}, "latest"],
                },
                source=self.name,
            )
            amount_out_base = decode_uint256(response.get("result"))
        except ProviderError:
            raise
        except Exception:
            return None

        amount_out_quote = amount_out_base / (10**quote_decimals)
        expected_out = amount_in_target * target_price
        if expected_out <= 0:
            return None
        price_impact = max(
            0.0, (expected_out - amount_out_quote) / expected_out * 100.0
        )
        return SwapQuote(
            token_in=str(target_side.get("symbol", "")).upper() or "TOKEN",
            token_out=str(quote_side.get("symbol", "")).upper() or "USDC",
            amount_in=amount_in_target,
            amount_out=amount_out_quote,
            execution_price=amount_out_quote / amount_in_target,
            price_impact_pct=price_impact,
            slippage_pct=price_impact,
        )
