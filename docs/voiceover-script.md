# NewsAlpha — human voiceover script (3:06)

Record against `docs/newsalpha-demo-silent.mp4` (no voice, subtitles burned in).
A single continuous track is best. A phone voice memo is fine.

## Recording notes

- Quiet room, phone/QuickTime, 44.1 or 48 kHz, mono.
- No music, no background noise.
- Read at a natural pace; do not rush. Small pauses are fine.
- Numbers are already written the way they should be spoken.
- `WHBAR` = "W-H-bar"; `HCS` = "H-C-S"; `SaucerSwap` = "sauce-er-swap".

Save as:

```text
docs/voiceover/voiceover.m4a   (or .wav)
```

Line-by-line is also fine:

```text
docs/voiceover/p1_1.m4a ... p1_9.m4a
docs/voiceover/p2_1.m4a ... p2_8.m4a
docs/voiceover/p3_1.m4a ... p3_4.m4a
docs/voiceover/hcs_1.m4a ... hcs_3.m4a
```

## Part 1 — GitHub + flow + five dimensions (0:00–1:12)

| Time | Line |
|---|---|
| 0:00–0:06 | NewsAlpha: an autonomous, news-driven trading agent on Hedera. |
| 0:06–0:14 | EQN news and a five-minute heartbeat drive one continuous loop. |
| 0:14–0:22 | The smart part is the intelligence layer: five dimensions, six tools. |
| 0:22–0:30 | News: what happened? Price: is the market confirming? |
| 0:30–0:38 | Liquidity: can we execute cleanly? On-chain: who is moving size? |
| 0:38–0:46 | Global: is the backdrop supportive? |
| 0:46–0:55 | The planner picks dimensions by event type. Weights: twenty, thirty, twenty, fifteen, fifteen. |
| 0:55–1:04 | Weighted data quality gates every trade. Low quality or confidence means HOLD, and no HCS. |
| 1:04–1:12 | Only BUY or SELL reaches the vault and SaucerSwap. |

Then 4 seconds of silence (1:12–1:16).

## Part 2 — local terminal run (1:16–2:26)

| Time | Line |
|---|---|
| 1:16–1:21 | Local repo run: python -m demo.video_demo. |
| 1:21–1:28 | The agent pulls BTC market data and five intelligence dimensions. |
| 1:28–1:36 | Signal: BTC SELL. Score minus zero point two eight. |
| 1:36–1:44 | This demo profile relaxes the priced-in gate to exercise the execution path. |
| 1:44–1:52 | The signal maps to a ten WHBAR sell. |
| 1:52–2:02 | NewsAlphaVault checks roles and limits, then calls SaucerSwap V2. |
| 2:02–2:12 | HCS writes one audit message: the decision, the execution, and the mapping. |
| 2:12–2:26 | Done: one real trade, one HCS message. The full audit is on HashScan. |

## Part 3 — HashScan transaction (2:26–2:51)

| Time | Line |
|---|---|
| 2:26–2:33 | The transaction is live on Hedera testnet, and it succeeded. |
| 2:33–2:40 | Child transfers: WHBAR out, USDC in. |
| 2:40–2:46 | Vault zero point one one seven two four two four four. |
| 2:46–2:51 | Real balances, and a real transaction hash. |

## HCS messages (2:51–3:06)

| Time | Line |
|---|---|
| 2:51–2:57 | The HCS topic is the audit trail. |
| 2:57–3:03 | Sequence seven records the decision and execution. |
| 3:03–3:06 | Replayable on HashScan. |

## After recording

Put the file under `docs/voiceover/` and tell me. I will:

1. Check levels and remove noise.
2. Align the track to the subtitle windows.
3. Mux it into `docs/newsalpha-demo.mp4`.
4. Keep the silent version as a backup.
