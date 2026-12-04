#!/usr/bin/env python3
"""Render the NewsAlpha intelligence-layer deep dive as a 1920x1080 SVG.

Five dimensions -> six tools -> weighted data_quality -> decision.

Usage:
    python docs/render_intelligence.py
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

W, H = 1920, 1080
FONT = "Helvetica Neue, Arial, PingFang SC, sans-serif"

BG = "#0B1220"
TEXT = "#E8EEF9"
MUTED = "#9DB0CC"
LINE = "#5E7594"
CYAN = "#22D3EE"
VIOLET = "#A78BFA"
AMBER = "#FBBF24"
EMERALD = "#34D399"
SKY = "#38BDF8"

parts: list[str] = []


def add(s: str) -> None:
    parts.append(s)


def text(x, y, s, *, size=15, fill=TEXT, weight="normal", anchor="start", opacity=1.0, spacing=0):
    add(
        f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
        f'fill="{fill}" fill-opacity="{opacity}" font-weight="{weight}" '
        f'letter-spacing="{spacing}" text-anchor="{anchor}">{escape(s)}</text>'
    )


def arrow(x1, y1, x2, y2, color=LINE, *, width=2.2):
    add(
        f'<path d="M{x1},{y1} L{x2},{y2}" fill="none" stroke="{color}" '
        f'stroke-width="{width}" stroke-linecap="round" '
        f'marker-end="url(#arrow-{color[1:]})"/>'
    )


def marker_defs() -> str:
    defs = ["<defs>"]
    for color in {CYAN, VIOLET, AMBER, EMERALD, SKY, LINE}:
        defs.append(
            f'<marker id="arrow-{color[1:]}" viewBox="0 0 10 10" refX="8" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
        )
    defs.append("</defs>")
    return "".join(defs)


add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
add(marker_defs())

# ---------------------------------------------------------------- header
text(96, 110, "02 · INTELLIGENCE LAYER", size=13, fill=VIOLET, weight="600", spacing=3)
text(96, 168, "5 dimensions, 6 tools", size=44, weight="700")
text(
    96,
    206,
    "The planner fetches only what the event needs, then scores how much to trust the result.",
    size=16,
    fill=MUTED,
)

# ---------------------------------------------------------------- table header
text(112, 254, "DIMENSION & QUESTION", size=12, fill=MUTED, weight="600", spacing=2)
text(440, 254, "TOOL / SOURCE", size=12, fill=MUTED, weight="600", spacing=2)
text(1060, 254, "SIGNALS", size=12, fill=MUTED, weight="600", spacing=2)
text(1520, 254, "WEIGHT", size=12, fill=MUTED, weight="600", spacing=2)

# ---------------------------------------------------------------- dimensions
rows = [
    (
        CYAN,
        "News",
        "What happened?",
        "get_recent_crypto_news · get_news_details",
        "EQN News · channel 11",
        "headline · body · event type · related tokens",
        0.20,
    ),
    (
        AMBER,
        "Price",
        "Is the market confirming?",
        "get_token_market_data",
        "Binance → Kraken / OKX",
        "spot · EMA20/50 · ATR · 24h change",
        0.30,
    ),
    (
        EMERALD,
        "Liquidity",
        "Can we execute cleanly?",
        "get_market_liquidity",
        "Binance order book",
        "depth · spread · slippage · price impact",
        0.20,
    ),
    (
        VIOLET,
        "On-chain",
        "Who is moving size?",
        "get_token_onchain_activity",
        "Hedera Mirror Node · v1 partial",
        "large HBAR transfers · transfer flow",
        0.15,
    ),
    (
        SKY,
        "Global",
        "Is the backdrop supportive?",
        "get_global_market_regime",
        "CoinGecko /global + /coins/markets",
        "BTC trend · risk_on / risk_off · dominance",
        0.15,
    ),
]

ROW_Y, ROW_H, GAP = 272, 100, 12
for i, (color, name, question, tool, source, signals, weight) in enumerate(rows):
    y = ROW_Y + i * (ROW_H + GAP)
    add(
        f'<rect x="80" y="{y}" width="1760" height="{ROW_H}" rx="14" '
        f'fill="{color}" fill-opacity="0.05" stroke="{color}" '
        f'stroke-opacity="0.22" stroke-width="1.2"/>'
    )
    add(f'<rect x="80" y="{y + 14}" width="4" height="{ROW_H - 28}" rx="2" fill="{color}"/>')

    text(112, y + 42, name, size=20, weight="700")
    text(112, y + 70, question, size=13, fill=MUTED, opacity=0.9)

    text(440, y + 42, tool, size=14)
    text(440, y + 70, source, size=13, fill=MUTED)

    text(1060, y + 46, signals, size=14, fill=MUTED)

    text(1520, y + 46, f"{int(weight * 100)}%", size=20, fill=color, weight="700")
    add(
        f'<rect x="1520" y="{y + 60}" width="240" height="8" rx="4" '
        f'fill="{color}" fill-opacity="0.15"/>'
    )
    add(
        f'<rect x="1520" y="{y + 60}" width="{240 * weight}" height="8" rx="4" '
        f'fill="{color}" fill-opacity="0.9"/>'
    )

# ---------------------------------------------------------------- bottom flow
text(96, 862, "How the five combine", size=13, fill=MUTED, weight="600", spacing=2)

boxes = [
    (
        80,
        540,
        EMERALD,
        "Per-dimension status",
        ["success · partial · unavailable", "stale data counts as partial"],
    ),
    (
        680,
        520,
        AMBER,
        "Weighted data_quality",
        ["0.0 – 1.0 coverage score", "weights 30 / 20 / 20 / 15 / 15"],
    ),
    (
        1260,
        580,
        SKY,
        "Feeds the decision",
        ["Analyst → Critic → Decision", "low quality → HOLD / reject"],
    ),
]
for x, w, color, title, lines in boxes:
    add(
        f'<rect x="{x}" y="886" width="{w}" height="104" rx="16" '
        f'fill="{color}" fill-opacity="0.06" stroke="{color}" '
        f'stroke-opacity="0.3" stroke-width="1.2"/>'
    )
    text(x + 26, 920, title, size=17, weight="600")
    text(x + 26, 946, lines[0], size=13, fill=MUTED)
    text(x + 26, 968, lines[1], size=13, fill=MUTED)

arrow(620, 938, 680, 938, EMERALD)
arrow(1200, 938, 1260, 938, AMBER)

text(
    W // 2,
    1040,
    "Planner by event type:  price-driven → no news fetch   ·   news-driven → all five   ·   unknown → four",
    size=13,
    fill=MUTED,
    anchor="middle",
    opacity=0.85,
)

svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
    f'viewBox="0 0 {W} {H}">\n' + "\n".join(parts) + "\n</svg>\n"
)

out = Path(__file__).resolve().parent / "newsalpha-intelligence.svg"
out.write_text(svg, encoding="utf-8")
print(f"wrote {out} ({len(svg):,} bytes)")
