"""Agent configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional


def _env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() else default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value is not None and value.strip() else default


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value is not None and value.strip() else default


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_optional(name: str) -> Optional[str]:
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() else None


@dataclass(frozen=True)
class AgentSettings:
    # Risk / sizing
    risk_per_trade_pct: float = 0.5
    max_asset_exposure_pct: float = 25.0
    min_trade_usd: float = 1.0
    liquidity_cap_pct: float = 1.0
    atr_stop_multiplier: float = 1.5
    min_stop_pct: float = 1.0
    take_profit_r: float = 2.0

    # Decision thresholds
    buy_threshold: float = 0.25
    sell_threshold: float = -0.25
    min_confidence: float = 0.60
    min_data_quality: float = 0.60
    max_priced_in: float = 0.70
    max_news_age_hours: float = 24.0
    min_edge_bps: float = 50.0
    max_slippage_bps: float = 100.0
    fee_bps: float = 30.0

    # Behaviour
    cooldown_seconds: int = 300
    decision_ttl_seconds: int = 900
    db_path: str = "agent.db"
    portfolio_path: Optional[str] = None

    # Optional LLM analyst
    llm_enabled: bool = False
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: Optional[str] = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 20.0

    @classmethod
    def from_env(cls) -> "AgentSettings":
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass

        api_key = _env_optional("LLM_API_KEY") or _env_optional("OPENAI_API_KEY")
        return cls(
            risk_per_trade_pct=_env_float("AGENT_RISK_PER_TRADE_PCT", 0.5),
            max_asset_exposure_pct=_env_float("AGENT_MAX_ASSET_EXPOSURE_PCT", 25.0),
            min_trade_usd=_env_float("AGENT_MIN_TRADE_USD", 1.0),
            liquidity_cap_pct=_env_float("AGENT_LIQUIDITY_CAP_PCT", 1.0),
            atr_stop_multiplier=_env_float("AGENT_ATR_STOP_MULTIPLIER", 1.5),
            min_stop_pct=_env_float("AGENT_MIN_STOP_PCT", 1.0),
            take_profit_r=_env_float("AGENT_TAKE_PROFIT_R", 2.0),
            buy_threshold=_env_float("AGENT_BUY_THRESHOLD", 0.25),
            sell_threshold=_env_float("AGENT_SELL_THRESHOLD", -0.25),
            min_confidence=_env_float("AGENT_MIN_CONFIDENCE", 0.60),
            min_data_quality=_env_float("AGENT_MIN_DATA_QUALITY", 0.60),
            max_priced_in=_env_float("AGENT_MAX_PRICED_IN", 0.70),
            max_news_age_hours=_env_float("AGENT_MAX_NEWS_AGE_HOURS", 24.0),
            min_edge_bps=_env_float("AGENT_MIN_EDGE_BPS", 50.0),
            max_slippage_bps=_env_float("AGENT_MAX_SLIPPAGE_BPS", 100.0),
            fee_bps=_env_float("AGENT_FEE_BPS", 30.0),
            cooldown_seconds=_env_int("AGENT_COOLDOWN_SECONDS", 300),
            decision_ttl_seconds=_env_int("AGENT_DECISION_TTL_SECONDS", 900),
            db_path=_env_str("AGENT_DB_PATH", "agent.db"),
            portfolio_path=_env_optional("AGENT_PORTFOLIO_PATH"),
            llm_enabled=_env_bool("LLM_ENABLED", bool(api_key)),
            llm_base_url=_env_str("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            llm_api_key=api_key,
            llm_model=_env_str("LLM_MODEL", "gpt-4o-mini"),
            llm_timeout_seconds=_env_float("LLM_TIMEOUT_SECONDS", 20.0),
        )


@lru_cache(maxsize=1)
def get_agent_settings() -> AgentSettings:
    return AgentSettings.from_env()
