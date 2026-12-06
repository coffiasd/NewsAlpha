"""Uniswap v3 liquidity + quote provider (Ethereum mainnet).

This is an optional AMM venue for the liquidity dimension. It reads the
WBTC/USDC 0.3% pool directly through JSON-RPC and asks QuoterV2 for an exact
input quote, so the agent gets a real AMM price and price impact instead of an
order-book approximation.

The default provider stays ``binance``; enable this one with
``LIQUIDITY_PROVIDER=uniswap_v3``. Nothing in the Hedera execution path changes.

Run standalone:

    python -m market_intelligence.liquidity.uniswap_v3
"""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from .models import AMMSnapshot, LiquiditySnapshot, MarketType, SwapQuote
from .provider import LiquidityProvider

# Uniswap v3 pool / QuoterV2 function selectors.
SLOT0 = "0x3850c7bd"
LIQUIDITY = "0x1a686502"
TOKEN0 = "0x0dfe1681"
TOKEN1 = "0xd21220a7"
DECIMALS = "0x313ce567"
BALANCE_OF = "0x70a08231"
QUOTE_EXACT_INPUT_SINGLE = "0xc6a5026a"

Q96 = 2**96
TARGET_ALIASES = {"BTC", "WBTC"}


def _address_word(address: str) -> str:
    return address.lower().replace("0x", "").rjust(64, "0")


def _uint_word(value: int) -> str:
    if value < 0:
        raise ValueError("uint256 cannot be negative")
    return f"{value:064x}"


def _hex_word(result: str, index: int = 0) -> int:
    if not isinstance(result, str) or not result.startswith("0x"):
        raise ProviderError("invalid_rpc_response", "RPC result was not hex")
    body = result[2:]
    start = index * 64
    if len(body) < start + 64:
        raise ProviderError("invalid_rpc_response", "RPC result was too short")
    return int(body[start : start + 64], 16)


def _hex_address(result: str, index: int = 0) -> str:
    return "0x" + f"{_hex_word(result, index):040x}"


def sqrt_price_x96_to_price(
    sqrt_price_x96: int, decimals0: int, decimals1: int
) -> float:
    """Price of token0 in token1 units."""
    if sqrt_price_x96 <= 0:
        raise ProviderError("invalid_pool_state", "sqrtPriceX96 must be positive")
    raw = (sqrt_price_x96 / Q96) ** 2
    return raw * (10 ** (decimals0 - decimals1))


def encode_quote_exact_input_single(
    token_in: str,
    token_out: str,
    amount_in: int,
    fee: int,
    sqrt_price_limit_x96: int = 0,
) -> str:
    """ABI-encode QuoterV2.quoteExactInputSingle((address,address,uint256,uint24,uint160))."""

    args = (
        _address_word(token_in)
        + _address_word(token_out)
        + _uint_word(amount_in)
        + _uint_word(fee)
        + _uint_word(sqrt_price_limit_x96)
    )
    return QUOTE_EXACT_INPUT_SINGLE + args


class UniswapV3LiquidityProvider(LiquidityProvider):
    """WBTC/USDC Uniswap v3 pool reader with QuoterV2 execution quotes."""

    name = "uniswap_v3"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.rpc_url = settings.uniswap_rpc_url.rstrip("/")
        self.pool = settings.uniswap_pool_address
        self.quoter = settings.uniswap_quoter_address
        self.fee = int(settings.uniswap_fee)
        self.wbtc = settings.uniswap_wbtc_address
        self.usdc = settings.uniswap_usdc_address
        self.venue = "uniswap_v3_mainnet"

    async def _call(self, to: str, data: str) -> str:
        payload = await self.http.post_json(
            self.rpc_url,
            json_body={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_call",
                "params": [{"to": to, "data": data}, "latest"],
            },
            source=self.name,
        )
        if not isinstance(payload, dict):
            raise ProviderError(
                "invalid_rpc_response", "RPC returned a non-object", source=self.name
            )
        if payload.get("error"):
            error = payload["error"]
            message = error.get("message") if isinstance(error, dict) else str(error)
            raise ProviderError(
                "rpc_error", f"eth_call failed: {message}", source=self.name
            )
        result = payload.get("result")
        if not isinstance(result, str) or not result.startswith("0x"):
            raise ProviderError(
                "invalid_rpc_response", "RPC result was not a hex string", source=self.name
            )
        return result

    async def get_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float],
        venue: Optional[str],
    ) -> LiquiditySnapshot:
        target = (token or "").strip().upper()
        if target not in TARGET_ALIASES:
            raise ProviderError(
                "no_data",
                f"Uniswap v3 provider is configured for WBTC/USDC, not {target or '?'}",
                source=self.name,
            )

        token0 = _hex_address(await self._call(self.pool, TOKEN0))
        token1 = _hex_address(await self._call(self.pool, TOKEN1))
        if {token0.lower(), token1.lower()} != {self.wbtc.lower(), self.usdc.lower()}:
            raise ProviderError(
                "invalid_pool",
                "configured Uniswap pool does not hold WBTC and USDC",
                source=self.name,
            )

        decimals0 = _hex_word(await self._call(token0, DECIMALS))
        decimals1 = _hex_word(await self._call(token1, DECIMALS))
        slot0 = await self._call(self.pool, SLOT0)
        sqrt_price_x96 = _hex_word(slot0, 0)
        pool_liquidity = _hex_word(await self._call(self.pool, LIQUIDITY))

        price0_in_1 = sqrt_price_x96_to_price(sqrt_price_x96, decimals0, decimals1)
        if token0.lower() == self.wbtc.lower():
            wbtc_decimals, usdc_decimals = decimals0, decimals1
            price_usd = price0_in_1  # USDC per WBTC
        else:
            wbtc_decimals, usdc_decimals = decimals1, decimals0
            price_usd = 1.0 / price0_in_1  # USDC per WBTC

        balance0 = _hex_word(
            await self._call(token0, BALANCE_OF + _address_word(self.pool))
        )
        balance1 = _hex_word(
            await self._call(token1, BALANCE_OF + _address_word(self.pool))
        )
        reserve0 = balance0 / (10**decimals0)
        reserve1 = balance1 / (10**decimals1)
        if token0.lower() == self.wbtc.lower():
            wbtc_reserve, usdc_reserve = reserve0, reserve1
        else:
            wbtc_reserve, usdc_reserve = reserve1, reserve0

        tvl_usd = wbtc_reserve * price_usd + usdc_reserve

        quote = None
        if trade_size_usd is not None and trade_size_usd > 0:
            quote = await self._quote_sell(
                wbtc_decimals=wbtc_decimals,
                usdc_decimals=usdc_decimals,
                price_usd=price_usd,
                trade_size_usd=trade_size_usd,
            )

        return LiquiditySnapshot(
            venue=self.venue,
            pair="WBTC/USDC",
            market_type=MarketType.AMM,
            timestamp=datetime.now(timezone.utc),
            pool=AMMSnapshot(
                token_in="WBTC",
                token_out="USDC",
                reserve_in=wbtc_reserve,
                reserve_out=usdc_reserve,
                fee_bps=self.fee / 100.0,
                token_in_price_usd=price_usd,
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

    async def _quote_sell(
        self,
        *,
        wbtc_decimals: int,
        usdc_decimals: int,
        price_usd: float,
        trade_size_usd: float,
    ) -> Optional[SwapQuote]:
        amount_in_wbtc = trade_size_usd / price_usd
        amount_in = int(round(amount_in_wbtc * (10**wbtc_decimals)))
        if amount_in <= 0:
            return None

        data = encode_quote_exact_input_single(
            self.wbtc, self.usdc, amount_in, self.fee
        )
        result = await self._call(self.quoter, data)
        amount_out = _hex_word(result, 0)
        if amount_out <= 0:
            return None

        amount_out_usdc = amount_out / (10**usdc_decimals)
        execution_price = amount_out_usdc / amount_in_wbtc
        impact_pct = (execution_price / price_usd - 1.0) * 100.0
        return SwapQuote(
            token_in="WBTC",
            token_out="USDC",
            amount_in=amount_in_wbtc,
            amount_out=amount_out_usdc,
            execution_price=execution_price,
            price_impact_pct=impact_pct,
            slippage_pct=abs(impact_pct),
        )


async def _demo() -> None:
    settings = dataclasses.replace(
        Settings.from_env(), liquidity_provider="uniswap_v3"
    )
    http = HttpClient(
        timeout_seconds=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
    )
    provider = UniswapV3LiquidityProvider(settings, http)
    try:
        snapshot = await provider.get_liquidity(
            token="BTC", trade_size_usd=1000.0, venue=None
        )
        pool = snapshot.pool
        print(f"venue       {snapshot.venue}")
        print(f"pair        {snapshot.pair}")
        print(f"spot        ${pool.token_in_price_usd:,.2f} / WBTC")
        print(f"tvl         ${snapshot.available_liquidity_usd:,.0f}")
        if snapshot.quote:
            quote = snapshot.quote
            print(
                f"$1k sell    {quote.amount_in:.6f} WBTC -> "
                f"{quote.amount_out:,.2f} USDC"
            )
            print(
                f"impact      {quote.price_impact_pct:+.3f}% "
                f"(slippage {quote.slippage_pct:.3f}%)"
            )
    finally:
        await http.close()


if __name__ == "__main__":
    asyncio.run(_demo())
