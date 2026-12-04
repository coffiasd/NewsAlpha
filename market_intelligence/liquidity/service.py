"""Market liquidity & order-flow service."""

from __future__ import annotations

from typing import List, Optional

from ..base import BaseService, ensure_utc, utcnow
from ..cache.manager import make_cache_key
from ..errors import ProviderError
from ..schemas import ToolError, ToolResponse
from . import amm, orderbook
from .models import (
    LiquidityData,
    LiquiditySnapshot,
    MarketType,
    PoolReserves,
    SwapQuote,
)
from .provider import LiquidityProvider


def _dedupe_errors(errors: List[ToolError]) -> List[ToolError]:
    seen = set()
    result: List[ToolError] = []
    for error in errors:
        if error.code in seen:
            continue
        seen.add(error.code)
        result.append(error)
    return result


class LiquidityService(BaseService):
    tool_name = "get_market_liquidity"

    def __init__(self, settings, http, cache, provider: LiquidityProvider) -> None:
        super().__init__(settings, http, cache)
        self.provider = provider

    async def get_market_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float] = None,
        venue: Optional[str] = None,
    ) -> ToolResponse[LiquidityData]:
        token = (token or "").strip().upper()
        if not token:
            return self._error(
                token=None,
                source=self.provider.name,
                message="token is required",
                code="invalid_arguments",
            )
        if trade_size_usd is not None and trade_size_usd <= 0:
            return self._error(
                token=token,
                source=self.provider.name,
                message="trade_size_usd must be positive",
                code="invalid_arguments",
            )

        cache_key = make_cache_key(
            "liquidity", self.provider.name, token, trade_size_usd, venue or "auto"
        )
        try:
            cached = await self.cache.get_or_create(
                cache_key,
                self.settings.cache_ttl_liquidity_seconds,
                lambda: self.provider.get_liquidity(
                    token=token, trade_size_usd=trade_size_usd, venue=venue
                ),
            )
        except ProviderError as exc:
            return self._from_provider_error(exc, token=token, source=self.provider.name)
        except Exception as exc:
            return self._error(
                token=token,
                source=self.provider.name,
                message=f"liquidity provider failed: {exc}",
                code="provider_error",
            )

        snapshot: LiquiditySnapshot = cached.value
        errors: List[ToolError] = []
        source = snapshot.venue or self.provider.name

        if snapshot.market_type == MarketType.CEX_ORDERBOOK:
            data = self._build_orderbook_data(snapshot, token, trade_size_usd, errors)
        else:
            data = self._build_amm_data(snapshot, token, trade_size_usd, errors)

        if snapshot.timestamp is None:
            stale = False
            data_timestamp = None
        else:
            data_timestamp = ensure_utc(snapshot.timestamp)
            stale = (
                utcnow() - data_timestamp
            ).total_seconds() > max(300.0, self.settings.cache_ttl_liquidity_seconds * 2)

        return self._success(
            data,
            token=token,
            source=source,
            data_timestamp=data_timestamp,
            stale=stale,
            extra={
                "cache_hit": cached.cache_hit,
                "cache_age_seconds": cached.age_seconds,
                "provider": self.provider.name,
                "venue": snapshot.venue,
                "pair": snapshot.pair,
                "market_type": snapshot.market_type.value,
                "trade_size_usd": trade_size_usd,
            },
            errors=_dedupe_errors(errors),
        )

    def _build_orderbook_data(
        self,
        snapshot: LiquiditySnapshot,
        token: str,
        trade_size_usd: Optional[float],
        errors: List[ToolError],
    ) -> LiquidityData:
        book = snapshot.order_book
        bids = book.bids if book else []
        asks = book.asks if book else []

        best_bid = snapshot.best_bid_usd or (bids[0].price_usd if bids else None)
        best_ask = snapshot.best_ask_usd or (asks[0].price_usd if asks else None)
        spread = orderbook.spread_bps(best_bid, best_ask)
        bid_depth = orderbook.depth_usd(bids)
        ask_depth = orderbook.depth_usd(asks)
        imbalance = orderbook.order_book_imbalance(bid_depth, ask_depth)

        if best_bid is None or best_ask is None:
            errors.append(
                ToolError(
                    code="order_book_unavailable",
                    message="best bid/ask unavailable for this venue",
                    source=snapshot.venue,
                )
            )
        if bid_depth is None or ask_depth is None:
            errors.append(
                ToolError(
                    code="depth_unavailable",
                    message="order-book depth is missing size data",
                    source=snapshot.venue,
                )
            )

        slippage_buy = None
        slippage_sell = None
        if trade_size_usd is not None:
            if asks:
                buy_result = orderbook.simulate_market_order(
                    asks, side="buy", trade_size_usd=trade_size_usd
                )
                if buy_result is not None:
                    slippage_buy = buy_result["slippage_pct"]
            if bids:
                sell_result = orderbook.simulate_market_order(
                    bids, side="sell", trade_size_usd=trade_size_usd
                )
                if sell_result is not None:
                    slippage_sell = sell_result["slippage_pct"]
            if slippage_buy is None and slippage_sell is None:
                errors.append(
                    ToolError(
                        code="slippage_unavailable",
                        message="could not simulate the requested trade size",
                        source=snapshot.venue,
                    )
                )

        estimated_slippage = (
            max(value for value in (slippage_buy, slippage_sell) if value is not None)
            if slippage_buy is not None or slippage_sell is not None
            else None
        )

        available = snapshot.available_liquidity_usd
        if available is None and bid_depth is not None and ask_depth is not None:
            available = bid_depth + ask_depth

        ratio = None
        if (
            snapshot.buy_volume_24h_usd is not None
            and snapshot.sell_volume_24h_usd is not None
            and snapshot.sell_volume_24h_usd > 0
        ):
            ratio = snapshot.buy_volume_24h_usd / snapshot.sell_volume_24h_usd

        if snapshot.buy_volume_24h_usd is None or snapshot.sell_volume_24h_usd is None:
            errors.append(
                ToolError(
                    code="order_flow_unavailable",
                    message="buy/sell volume is unavailable",
                    source=snapshot.venue,
                )
            )

        return LiquidityData(
            venue=snapshot.venue,
            pair=snapshot.pair,
            market_type=snapshot.market_type,
            trade_size_usd=trade_size_usd,
            best_bid_usd=best_bid,
            best_ask_usd=best_ask,
            spread_bps=spread,
            bid_depth_usd=bid_depth,
            ask_depth_usd=ask_depth,
            order_book_imbalance=imbalance,
            buy_volume_24h_usd=snapshot.buy_volume_24h_usd,
            sell_volume_24h_usd=snapshot.sell_volume_24h_usd,
            buy_sell_volume_ratio=ratio,
            volume_24h_usd=snapshot.volume_24h_usd,
            estimated_slippage_pct=estimated_slippage,
            slippage_buy_pct=slippage_buy,
            slippage_sell_pct=slippage_sell,
            price_impact_pct=None,
            available_liquidity_usd=available,
            liquidity_change_24h_pct=snapshot.liquidity_change_24h_pct,
        )

    def _build_amm_data(
        self,
        snapshot: LiquiditySnapshot,
        token: str,
        trade_size_usd: Optional[float],
        errors: List[ToolError],
    ) -> LiquidityData:
        pool = snapshot.pool
        quote = snapshot.quote

        if pool is None:
            errors.append(
                ToolError(
                    code="pool_unavailable",
                    message="AMM pool reserves are unavailable",
                    source=snapshot.venue,
                )
            )
        else:
            if (
                quote is None
                and trade_size_usd is not None
                and pool.token_in_price_usd
                and pool.token_in_price_usd > 0
            ):
                amount_in = trade_size_usd / pool.token_in_price_usd
                result = amm.constant_product_quote(
                    reserve_in=pool.reserve_in,
                    reserve_out=pool.reserve_out,
                    amount_in=amount_in,
                    fee_bps=pool.fee_bps,
                )
                if result is not None:
                    quote = SwapQuote(
                        token_in=pool.token_in,
                        token_out=pool.token_out,
                        amount_in=amount_in,
                        amount_out=result["amount_out"],
                        execution_price=result["execution_price"],
                        price_impact_pct=result["price_impact_pct"],
                        slippage_pct=result["slippage_pct"],
                    )
            if quote is None and trade_size_usd is not None:
                errors.append(
                    ToolError(
                        code="swap_quote_unavailable",
                        message=(
                            "no AMM quote for the requested trade size; provide "
                            "pool token_in_price_usd or a provider quote"
                        ),
                        source=snapshot.venue,
                    )
                )

        if snapshot.volume_24h_usd is None:
            errors.append(
                ToolError(
                    code="volume_unavailable",
                    message="AMM 24h volume is not available from this provider",
                    source=snapshot.venue,
                )
            )
        if snapshot.buy_volume_24h_usd is None or snapshot.sell_volume_24h_usd is None:
            errors.append(
                ToolError(
                    code="order_flow_unavailable",
                    message="AMM buy/sell volume split requires swap-level data",
                    source=snapshot.venue,
                )
            )

        ratio = None
        if (
            snapshot.buy_volume_24h_usd is not None
            and snapshot.sell_volume_24h_usd is not None
            and snapshot.sell_volume_24h_usd > 0
        ):
            ratio = snapshot.buy_volume_24h_usd / snapshot.sell_volume_24h_usd

        pool_reserves = None
        if pool is not None:
            pool_reserves = PoolReserves(
                token0=pool.token_in,
                token1=pool.token_out,
                reserve0=pool.reserve_in,
                reserve1=pool.reserve_out,
            )

        available = snapshot.available_liquidity_usd
        if available is None and pool is not None:
            available = pool.tvl_usd

        return LiquidityData(
            venue=snapshot.venue,
            pair=snapshot.pair,
            market_type=snapshot.market_type,
            trade_size_usd=trade_size_usd,
            best_bid_usd=None,
            best_ask_usd=None,
            spread_bps=None,
            bid_depth_usd=None,
            ask_depth_usd=None,
            order_book_imbalance=None,
            buy_volume_24h_usd=snapshot.buy_volume_24h_usd,
            sell_volume_24h_usd=snapshot.sell_volume_24h_usd,
            buy_sell_volume_ratio=ratio,
            volume_24h_usd=snapshot.volume_24h_usd,
            estimated_slippage_pct=quote.slippage_pct if quote else None,
            slippage_buy_pct=quote.slippage_pct if quote else None,
            slippage_sell_pct=quote.slippage_pct if quote else None,
            price_impact_pct=quote.price_impact_pct if quote else None,
            available_liquidity_usd=available,
            liquidity_change_24h_pct=snapshot.liquidity_change_24h_pct,
            pool_reserves=pool_reserves,
            pool_tvl_usd=pool.tvl_usd if pool else None,
            pool_volume_24h_usd=pool.volume_24h_usd if pool else None,
            swap_quote=quote,
        )
