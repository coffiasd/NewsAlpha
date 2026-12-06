# NewsAlpha demo video — 3:30 plan (hard cap 4:00)

ETHGlobal rules: 2–4 minutes, 720p+, audio, no music. Target **3:30–3:45**.

## Storyboard

| Time | Visual | Say |
|---|---|---|
| 0:00–0:18 | Flow diagram, zoom on title | Hook: news → decision → execution → proof |
| 0:18–0:50 | Full flow diagram, highlight the 5 stages | One autonomous loop, no hand-waving |
| 0:50–1:45 | Terminal: heartbeat JSON; cut to flow | Real testnet run: BTC SELL → WHBAR SELL → 23.17 USDC |
| 1:45–2:30 | Intelligence diagram (5 rows) | The differentiator: 5 dimensions + data_quality + HOLD |
| 2:30–3:00 | Vault code / HashScan vault page | Guardrails: roles, limits, pause, no withdrawal |
| 3:00–3:25 | HashScan HCS message | One trade = one HCS message, replayable |
| 3:25–3:45 | Tests + GitHub + end card | Proof, roadmap, closing line |

## English voiceover (read at a normal pace)

**[0:00]**
News hits the tape in seconds. Markets reprice in minutes. Most AI trading agents stop at a chat reply. NewsAlpha goes end to end: it reads the news, checks five market dimensions, decides, executes on Hedera, and proves the trade on-chain.

**[0:18]**
This is one loop. EQN news and a five-minute heartbeat feed the planner. The planner selects the intelligence it needs. An analyst, a critic and a weighted score produce BUY, SELL or HOLD. The signal is mapped to the tradable WHBAR pair, and sent through NewsAlphaVault to SaucerSwap. One HCS message records the result.

**[0:50]**
This is a real testnet run. The analysis asset is BTC. Execution is WHBAR, because that is the liquid SaucerSwap pair on Hedera testnet. The agent scores BTC at minus zero point three two, with zero point seven confidence, and zero point nine three data quality. That is a SELL.

**[1:10]**
The signal maps to a ten-WHBAR sell. The vault checks the bot role, the pause switch, and the per-trade and daily limits, then calls SaucerSwap V2. The fill returns twenty-three point one seven USDC. Real transaction, real balances, verifiable on HashScan.

**[1:45]**
Why five dimensions? Because news alone is not a trade. The planner picks dimensions by event type. News-driven events use all five. Price-driven events skip the article. News, price, liquidity, Hedera on-chain flows and the global regime are fetched in parallel. Each returns success, partial or unavailable. Stale data counts as partial. The weighted coverage becomes data_quality, and that gates the trade. If quality, confidence or edge is too low, the agent holds. No position, no trade, no HCS write.

**[2:30]**
Execution is deliberately boring. The bot key can only call buy and sell. The admin controls deposits, pairs, limits and pause. Funds sit in the vault, not in the agent. Per-trade and daily limits are enforced in Solidity before the router call. The agent cannot withdraw.

**[3:00]**
After the fill, one HCS message records the decision, the execution, and the BTC-to-WHBAR mapping. One trade, one audit message. Anyone can replay it from Mirror Node or HashScan. No trust in our logs.

**[3:25]**
The system is tested: ninety-six Python tests, twenty Foundry tests, and three fork tests against the real SaucerSwap router and pool. Next: QuoterV2-based minAmountOut, live take-profit and stop-loss, and multi-asset mappings.

**[3:40]**
NewsAlpha doesn’t just read the news. It decides whether the market has mispriced it, executes inside hard limits, and proves every trade on-chain.

## Chinese beats (for recording)

1. **0:00 钩子**：新闻秒级出现，市场分钟级定价；NewsAlpha 做到“读新闻 → 五维判断 → 链上执行 → HCS 证明”。
2. **0:18 全景**：5 分钟心跳；planner 选维度；analyst/critic/score 出信号；BTC 信号映射 WHBAR；vault 调 SaucerSwap；一条 HCS。
3. **0:50 真实运行**：BTC SELL（score -0.32 / conf 0.70 / quality 0.93）→ 卖 10 WHBAR → 收到 23.17 USDC。
4. **1:45 五维是重点**：news / price / liquidity / on-chain / global；按事件类型动态选；权重 20/30/20/15/15；数据质量门槛 + HOLD 不写链。
5. **2:30 风控**：bot 只能 buy/sell；admin 管钱、限额、暂停；资金在 vault；链上限额。
6. **3:00 审计**：一笔交易一条 HCS，含 decision + execution + BTC→WHBAR mapping。
7. **3:25 证明与收尾**：96 Python / 20 Foundry / 3 fork；下一步 QuoterV2、TP/SL、多资产。

## What to show on screen

Pre-open these tabs:

```text
docs/newsalpha-flow.png
docs/newsalpha-intelligence.png
https://hashscan.io/testnet/topic/0.0.11724376  (Messages tab)
https://hashscan.io/testnet/contract/0.0.11724244
https://hashscan.io/testnet/transaction/0x0150a23d705a00cc8aa7dc2d62ef4c76484a860b1e27188d5eaf3a1ecc8f8b59
https://github.com/coffiasd/NewsAlpha
```

Terminal shot (use the real captured run):

```text
BTC SELL  score -0.3229  confidence 0.6973  data_quality 0.925
WHBAR SELL 10  ->  23.17 USDC
vault tx 0x0150a2...
HCS seq 1  topic 0.0.11724376
```

If you want a fresh run on camera:

```bash
echo '{"btc_position_open": true}' > demo/heartbeat_state.json
python -m demo.heartbeat --once
```

Check the signal first. If it is HOLD, use the recorded Dec 4 run and say “this is a real testnet run”, don’t fake a trade.

## Recording checklist

- 1920×1080, 30 fps, microphone on, **no music**.
- Terminal font 18–20 pt, dark theme, zoom 110–125%.
- Hide `.env`, private keys, unrelated tabs and notifications.
- Say **Hedera testnet**; never imply mainnet or profitability.
- Keep the video under 4:00. If long, cut the tests line first, not the intelligence section.
- One take per section is fine; hard cuts are acceptable.

## Closing line (use verbatim)

> NewsAlpha doesn’t just read the news. It decides whether the market has mispriced it, executes inside hard limits, and proves every trade on-chain.
