"""Agent schemas: news event, portfolio, evidence, thesis, decision."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from market_intelligence.global_market.models import GlobalMarketData
from market_intelligence.liquidity.models import LiquidityData
from market_intelligence.news.models import NewsDetails
from market_intelligence.onchain.models import OnchainActivityData
from market_intelligence.price.models import TokenMarketData


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SignalAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    REJECT = "REJECT"


class Direction(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class Impact(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Novelty(str, Enum):
    NEW = "new"
    KNOWN = "known"
    RUMOR = "rumor"
    STALE = "stale"


class Verdict(str, Enum):
    SUPPORT = "support"
    OPPOSE = "oppose"
    UNCERTAIN = "uncertain"


class NewsEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    news_id: Optional[str] = None
    title: str
    content: Optional[str] = None
    source: str = "unknown"
    published_at: datetime
    url: Optional[str] = None
    event_type: Optional[str] = None
    related_tokens: List[str] = Field(default_factory=list)
    channels: List[str] = Field(default_factory=list)

    @classmethod
    def from_details(cls, details: NewsDetails) -> "NewsEvent":
        return cls(
            news_id=details.news_id,
            title=details.title,
            content=details.body or details.content,
            source=details.source,
            published_at=details.published_at,
            url=details.url,
            event_type=details.event_type,
            related_tokens=details.related_tokens,
            channels=details.channels,
        )


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset: str
    quantity: float
    entry_price_usd: Optional[float] = None
    market_price_usd: Optional[float] = None
    market_value_usd: Optional[float] = None
    unrealized_pnl_pct: Optional[float] = None
    weight_pct: Optional[float] = None
    take_profit_pct: Optional[float] = 5.0
    stop_loss_pct: Optional[float] = 2.5


class PortfolioSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = "static"
    equity_usd: float = 0.0
    cash_usd: float = 0.0
    positions: List[Position] = Field(default_factory=list)
    daily_remaining_usd: Optional[float] = None
    max_trade_usd: Optional[float] = None
    max_open_positions: int = 3
    drawdown_pct: float = 0.0
    vault_paused: bool = False

    def position(self, asset: str) -> Optional[Position]:
        wanted = asset.upper()
        for position in self.positions:
            if position.asset.upper() == wanted:
                return position
        return None

    @property
    def open_positions_count(self) -> int:
        return len([p for p in self.positions if (p.quantity or 0) > 0])


class ToolPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimensions: List[str]
    reason: str


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    ref: Optional[str] = None
    fact: str


class EvidencePack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    news: Optional[NewsDetails] = None
    price: Optional[TokenMarketData] = None
    liquidity: Optional[LiquidityData] = None
    onchain: Optional[OnchainActivityData] = None
    global_market: Optional[GlobalMarketData] = None

    tool_statuses: Dict[str, str] = Field(default_factory=dict)
    tool_errors: Dict[str, List[str]] = Field(default_factory=dict)
    quality: float = 0.0
    missing_dimensions: List[str] = Field(default_factory=list)
    collected_at: datetime = Field(default_factory=utcnow)


class TradeThesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset: str
    direction: Direction
    impact: Impact
    confidence: float = Field(ge=0.0, le=1.0)
    novelty: Novelty
    priced_in_probability: float = Field(ge=0.0, le=1.0)
    expected_move_pct: float
    horizon: str = "hours"
    evidence: List[EvidenceItem] = Field(default_factory=list)
    counter_evidence: List[EvidenceItem] = Field(default_factory=list)
    invalidation: str = ""
    reasoning: str = ""
    data_gaps: List[str] = Field(default_factory=list)


class Critique(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contradictions: List[str] = Field(default_factory=list)
    missing_evidence: List[str] = Field(default_factory=list)
    revised_confidence: float = 0.0
    verdict: Verdict = Verdict.UNCERTAIN
    reasons: List[str] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    news: float = 0.0
    price: float = 0.0
    regime: float = 0.0
    onchain: float = 0.0
    portfolio_fit: float = 0.0
    priced_in_penalty: float = 0.0
    total: float = 0.0
    weights: Dict[str, float] = Field(default_factory=dict)


class SizeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    size_usd: float
    size_asset: float
    entry_price_usd: float
    stop_loss_pct: float
    take_profit_pct: float


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: str
    asset: str
    action: SignalAction
    score: float = 0.0
    confidence: float = 0.0
    size_usd: float = 0.0
    size_asset: float = 0.0
    entry_price_usd: Optional[float] = None
    stop_loss_pct: Optional[float] = None
    take_profit_pct: Optional[float] = None
    expected_edge_bps: Optional[float] = None
    valid_until: datetime
    regime: Optional[str] = None
    data_quality: float = 0.0
    why: str = ""
    counter_evidence: List[str] = Field(default_factory=list)
    invalidation: str = ""
    evidence_refs: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)

    def to_hcs_payload(self) -> Dict[str, Any]:
        """Compact audit payload; full evidence stays off-chain."""

        return {
            "event": "TRADE_DECISION",
            "decision_id": self.decision_id,
            "asset": self.asset,
            "action": self.action.value,
            "score": round(self.score, 4),
            "confidence": round(self.confidence, 4),
            "size_usd": round(self.size_usd, 4),
            "entry_price_usd": self.entry_price_usd,
            "take_profit_pct": self.take_profit_pct,
            "stop_loss_pct": self.stop_loss_pct,
            "expected_edge_bps": self.expected_edge_bps,
            "regime": self.regime,
            "data_quality": round(self.data_quality, 4),
            "valid_until": self.valid_until.isoformat(),
            "created_at": self.created_at.isoformat(),
        }


class ExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = "skipped"
    tx_id: Optional[str] = None
    message: str = ""


class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node: str
    status: str
    detail: str = ""
    duration_ms: float = 0.0
    timestamp: datetime = Field(default_factory=utcnow)


class AgentState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: NewsEvent
    asset: str
    plan: Optional[ToolPlan] = None
    portfolio: Optional[PortfolioSnapshot] = None
    evidence: Optional[EvidencePack] = None
    thesis: Optional[TradeThesis] = None
    critique: Optional[Critique] = None
    scores: Optional[ScoreBreakdown] = None
    decision: Optional[Decision] = None
    trace: List[TraceEvent] = Field(default_factory=list)
    recent_decisions: List[Dict[str, Any]] = Field(default_factory=list)


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision
    state: AgentState
    execution: Optional[ExecutionResult] = None
    audit: Dict[str, Any] = Field(default_factory=dict)

    def to_vault_signal(
        self,
        *,
        min_amount_out_units: int,
        config: Optional[Any] = None,
        deadline_seconds: int = 300,
    ) -> Any:
        """Convert the decision to the fixed executable signal schema."""

        from .signals import VaultSignalConfig, VaultTradeSignal

        return VaultTradeSignal.from_agent_result(
            self,
            config=config or VaultSignalConfig(),
            min_amount_out_units=min_amount_out_units,
            deadline_seconds=deadline_seconds,
        )
