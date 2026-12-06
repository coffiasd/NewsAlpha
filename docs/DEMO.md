# Demo video runbook

Final cut: [`newsalpha-demo.mp4`](newsalpha-demo.mp4) — 2:02, 1470×900, 30 fps,
H.264 + AAC 48 kHz mono narration, subtitles burned in.

Editable transcript: [`subtitles/newsalpha-demo.srt`](subtitles/newsalpha-demo.srt).

## Chapters

| Time | Scene | What it shows |
|---|---|---|
| 0:00–0:49 | GitHub + intelligence layer | README flow, then all five dimensions, weights and the `data_quality` gate |
| 0:49–1:32 | Local terminal | `python -m demo.video_demo` maps BTC SELL to a 10 WHBAR sell and executes it |
| 1:32–1:52 | HashScan transaction | Successful tx, child transfers, vault contract and balances |
| 1:52–2:02 | HCS messages | Sequence 7 records the decision, execution and BTC → WHBAR mapping |

The 0:49–1:32 section is a real testnet run, not a mock. The terminal prints the
same transaction hash that appears in the HCS message.

## Recording sources

| Asset | File |
|---|---|
| Part 1 animation | `video-part1-v3.html` (Playwright screen capture) |
| Part 2 terminal | `demo/run_video_terminal.sh` + `demo/video_demo.py` |
| Part 3 transaction | HashScan testnet transaction page |
| Part 4 HCS | HashScan testnet topic `0.0.11724376`, Messages tab |

## Audio

Narration is 26 lines generated with Fish Audio and fitted to the subtitle
windows. Lines are placed on a silent bed, so pauses stay short (0.45–0.55 s)
and each sentence lands on the visual beat it describes. Subtitles are burned
with libass from the ASS files in `subtitles/`.

To rebuild after changing a line:

```bash
# per-line clips are fitted with atempo/apad, then concatenated to a single bed
ffmpeg -i newsalpha-demo-silent.mp4 -i narration.wav \
  -map 0:v -map 1:a -c:v copy -c:a aac -ar 48000 -b:a 160k \
  -af "loudnorm=I=-16:TP=-1.5:LRA=11" -shortest newsalpha-demo.mp4
```

## Regenerating the terminal clip

```bash
# terminal window must be focused; the script waits for demo/video_start
./demo/run_video_terminal.sh
```

`demo/video_demo.py` uses a demo-only profile (`max_priced_in=1.01`,
`sell_threshold=-0.20`) so a bearish BTC signal exercises the execution path
instead of stopping at the priced-in gate. The normal profile is unchanged.
