from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_global_snapshot
from market_intelligence.global_market.models import (
    GlobalSnapshot,
    MarketRegime,
    PricePoint,
)
from market_intelligence.global_market.provider import (
    StaticGlobalMarketProvider,
    StubGlobalMarketProvider,
)
from market_intelligence.global_market.regime import (
    calculate_correlation,
    classify_regime,
    pearson_correlation,
    relative_performance,
)
from market_intelligence.global_market.service import GlobalMarketService


def _points(values, start=None):
    start = start or datetime.now(timezone.utc)
    return [
        PricePoint(timestamp=start - timedelta(hours=len(values) - 1 - index), price_usd=value)
        for index, value in enumerate(values)
    ]


def test_pearson_correlation() -> None:
    assert pearson_correlation([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)
    assert pearson_correlation([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)
    assert pearson_correlation([1, 2], [1, 2]) is not None
    assert pearson_correlation([1], [1]) is None
    assert pearson_correlation([1, 1, 1], [1, 2, 3]) is None


def test_correlation_and_relative_performance() -> None:
    start = datetime.now(timezone.utc)
    btc = _points([100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111], start)
    target = _points(
        [10, 10.2, 10.4, 10.6, 10.8, 11.0, 11.2, 11.4, 11.6, 11.8, 12.0, 12.2],
        start,
    )

    correlation, sample_size = calculate_correlation(target, btc)
    assert sample_size == 12
    assert correlation == pytest.approx(1.0)
    assert relative_performance(target, btc) == pytest.approx((12.2 - 10) / 10 * 100 - (111 - 100) / 100 * 100)

    short_corr, short_size = calculate_correlation(target[:5], btc[:5])
    assert short_corr is None
    assert short_size == 5


def test_regime_classification() -> None:
    risk_on, reasons, used = classify_regime(
        {
            "btc_change_24h_pct": 2.0,
            "eth_change_24h_pct": 1.5,
            "total_market_cap_change_24h_pct": 1.2,
            "market_volatility_pct": 2.0,
        }
    )
    assert risk_on == MarketRegime.RISK_ON
    assert len(reasons) >= 3
    assert "btc_change_24h_pct" in used

    risk_off, _, _ = classify_regime(
        {
            "btc_change_24h_pct": -2.0,
            "eth_change_24h_pct": -1.5,
            "total_market_cap_change_24h_pct": -1.2,
        }
    )
    assert risk_off == MarketRegime.RISK_OFF

    neutral, _, _ = classify_regime(
        {
            "btc_change_24h_pct": 1.0,
            "eth_change_24h_pct": -1.0,
            "total_market_cap_change_24h_pct": 0.0,
        }
    )
    assert neutral == MarketRegime.NEUTRAL

    high_vol, _, _ = classify_regime(
        {
            "btc_change_24h_pct": 0.5,
            "eth_change_24h_pct": 0.5,
            "market_volatility_pct": 6.0,
        }
    )
    assert high_vol == MarketRegime.HIGH_VOLATILITY

    high_vol_single_trend, _, _ = classify_regime(
        {"btc_change_24h_pct": 0.5, "market_volatility_pct": 6.0}
    )
    assert high_vol_single_trend == MarketRegime.HIGH_VOLATILITY

    missing, reasons, _ = classify_regime({"btc_change_24h_pct": 1.0})
    assert missing is None
    assert "insufficient" in reasons[0]


def _service(provider) -> GlobalMarketService:
    return GlobalMarketService(Settings(), None, TTLCache(), provider)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_global_market_success() -> None:
    service = _service(
        StaticGlobalMarketProvider(
            {"HBAR": make_global_snapshot("HBAR"), "GLOBAL": make_global_snapshot("HBAR")}
        )
    )
    response = await service.get_global_market_regime(target_token="HBAR")
    assert response.status.value == "success"
    data = response.data
    assert data is not None
    assert data.regime == MarketRegime.RISK_ON
    assert data.target_btc_correlation is not None
    assert data.correlation_sample_size is not None
    assert data.correlation_sample_size >= 24
    assert data.target_relative_performance_pct is not None
    assert len(data.metrics_used) >= 2


@pytest.mark.asyncio
async def test_global_market_missing_metrics_is_partial() -> None:
    snapshot = GlobalSnapshot(
        source="fixture",
        timestamp=datetime.now(timezone.utc),
        btc_price_usd=90_000,
        btc_change_24h_pct=1.0,
    )
    service = _service(StaticGlobalMarketProvider({"GLOBAL": snapshot}))
    response = await service.get_global_market_regime(target_token="HBAR")
    assert response.status.value == "partial"
    assert response.data is not None
    assert response.data.regime is None
    assert any(error.code == "regime_unavailable" for error in response.errors)


@pytest.mark.asyncio
async def test_global_market_stub_is_unavailable() -> None:
    service = _service(StubGlobalMarketProvider())
    response = await service.get_global_market_regime()
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "provider_not_configured"
