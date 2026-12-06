# Uniswap integration feedback — NewsAlpha

## What we integrated

NewsAlpha is a news-driven trading agent. The execution path is Hedera +
SaucerSwap; the **liquidity dimension** can now use Uniswap v3 on Ethereum
mainnet as an independent AMM venue.

- Pool: `WBTC/USDC` 0.3% — `0x99ac8cA7087fA4A2A1FB6357269965A2014ABc35`
- Reads: `token0`, `token1`, `decimals`, `slot0`, `liquidity`, and both pool
  token balances through `eth_call`
- Quote: `QuoterV2.quoteExactInputSingle` for the requested trade size
- Defaults are unchanged: `LIQUIDITY_PROVIDER=binance`; the Hedera demo never
  touches Uniswap unless the operator opts in

Relevant code:

| File | What |
|---|---|
| `market_intelligence/liquidity/uniswap_v3.py` | pool reader, price math, QuoterV2 quote (L139 `get_liquidity`, L226 `_quote_sell`) |
| `market_intelligence/app.py` | `LIQUIDITY_PROVIDER=uniswap_v3` selector (L123) |
| `tests/test_liquidity_uniswap_v3.py` | mocked RPC, sqrt-price math, quote encoding |
| `.env.example` | optional `UNISWAP_RPC_URL` |

Run it:

```bash
python -m market_intelligence.liquidity.uniswap_v3
DEMO_EXECUTE=false LIQUIDITY_PROVIDER=uniswap_v3 python -m demo.heartbeat --once
```

## Why this integration

Hedera testnet has one usable pair, so NewsAlpha analyzes BTC and executes
WHBAR. Adding a Uniswap v3 WBTC/USDC reader gives the agent a second,
independent BTC price and price-impact source on a deep AMM, without changing
the audited execution path. The same `LiquidityProvider` interface is used by
the Binance order-book adapter, so downstream scoring is unchanged.

## What worked well

- Public RPC + `eth_call` was enough; no API key or indexer needed for spot
  price, liquidity and an executable quote.
- QuoterV2 is deterministic and returns the post-swap sqrt price, which made it
  easy to derive execution price and impact.
- The existing `LiquiditySnapshot` / `SwapQuote` models fit the AMM case with no
  schema changes.

## Friction / docs gaps

1. **Struct ABI for QuoterV2.** `quoteExactInputSingle` takes a 5-field struct,
   but the docs show the Solidity signature rather than a minimal ABI-encoded
   example. We had to hand-encode five static words and the `0xc6a5026a`
   selector. A copy-paste `eth_call` example (viem/ethers/Python) would save
   time.
2. **`slot0` price math.** `sqrtPriceX96` needs `(sqrt / 2^96)^2` and decimal
   scaling by `10^(dec0-dec1)`. The direction (token1 per token0) is easy to
   invert; one worked example per common pair would help.
3. **Pool discovery.** Finding the canonical WBTC/USDC 0.3% pool meant calling
   `factory.getPool(tokenA, tokenB, fee)` manually. A “known pools” table or a
   tiny resolver endpoint would remove a whole class of wrong-pool bugs.
4. **Quoter is not `view`.** QuoterV2 reverts to return data, so it must be
   called with `eth_call`; this is implied but not obvious from the first
   example.
5. **Volume / TVL.** The v3 subgraph now needs an API key, so 24h volume is not
   available from a plain RPC read. We report volume as unavailable instead of
   estimating it from TVL.
6. **Spot vs executable price.** `slot0` is a spot price; the quote is the
   number that matters for slippage. The docs could state this distinction more
   directly for agent builders.

## Suggestions

- Publish a “read-only pool state + quote” recipe for Python/TypeScript,
  including decimal scaling and selector constants.
- Document `factory.getPool` discovery next to the pool address examples.
- Provide a hosted quote endpoint or SDK helper that returns `amountOut` and
  `priceImpact` without requiring an RPC provider.
- For agent hackathons, show a minimal `LiquidityProvider`-style adapter; that
  is the shape most trading agents need.

## Status

- Integration is additive and tested (`pytest tests/test_liquidity_uniswap_v3.py`).
- Uniswap Developer Feedback Form: submit at
  <https://developers.uniswap.org/hackathon-feedback> and point it at this
  file (`https://github.com/coffiasd/NewsAlpha/blob/main/FEEDBACK.md`).
