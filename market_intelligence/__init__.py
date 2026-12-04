"""NewsAlpha market intelligence tools.

Five independent dimensions exposed to an LLM agent:

1. Crypto news intelligence
2. Price action & technical data
3. Market liquidity & order flow
4. On-chain intelligence
5. Global market regime

The package intentionally separates:
- providers: where data comes from (replaceable)
- services: validation, calculation, caching, response shaping
- tools: LLM function-calling registry
"""

from .app import MarketIntelligence, build_market_intelligence

__all__ = ["MarketIntelligence", "build_market_intelligence"]
