"""NewsAlpha agent: 5-dimension evidence -> BUY/SELL/HOLD signal."""

from .graph import TradingAgent, build_agent
from .signals import (
    VaultSignalConfig,
    VaultTradeSignal,
    mock_buy_signal,
    mock_sell_signal,
)
from .schemas import (
    AgentResult,
    AgentState,
    Decision,
    Direction,
    ExecutionResult,
    NewsEvent,
    PortfolioSnapshot,
    SignalAction,
    TradeThesis,
)

__all__ = [
    "TradingAgent",
    "build_agent",
    "AgentResult",
    "AgentState",
    "Decision",
    "Direction",
    "ExecutionResult",
    "NewsEvent",
    "PortfolioSnapshot",
    "SignalAction",
    "TradeThesis",
    "VaultSignalConfig",
    "VaultTradeSignal",
    "mock_buy_signal",
    "mock_sell_signal",
]
