#!/usr/bin/env python3
"""Render the simplified NewsAlpha flow as a 1920x1080 SVG (English).

Five stages, one HOLD branch, one verification line.

Usage:
    python docs/render_flow.py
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
ROSE = "#FB7185"

parts: list[str] = []


def add(s: str) -> None:
    parts.append(s)


def text(x, y, s, *, size=15, fill=TEXT, weight="normal", anchor="start", opacity=1.0, spacing=0):
    add(
        f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
        f'fill="{fill}" fill-opacity="{opacity}" font-weight="{weight}" '
        f'letter-spacing="{spacing}" text-anchor="{anchor}">{escape(s)}</text>'
    )


def card(x, y, w, h, color):
    add(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="20" '
        f'fill="{color}" fill-opacity="0.07" stroke="{color}" '
        f'stroke-opacity="0.55" stroke-width="1.5"/>'
    )


def arrow(x1, y1, x2, y2, color=LINE, *, width=2.5, dashed=False):
    dash = ' stroke-dasharray="7 6"' if dashed else ""
    add(
        f'<path d="M{x1},{y1} L{x2},{y2}" fill="none" stroke="{color}" '
        f'stroke-width="{width}" stroke-linecap="round"{dash} '
        f'marker-end="url(#arrow-{color[1:]})"/>'
    )


def pill(x, y, w, label, color):
    add(
        f'<rect x="{x}" y="{y}" width="{w}" height="34" rx="17" '
        f'fill="{color}" fill-opacity="0.10" stroke="{color}" '
        f'stroke-opacity="0.4" stroke-width="1.2"/>'
    )
    text(x + w / 2, y + 22, label, size=13, fill=color, weight="600", anchor="middle")


# ---------------------------------------------------------------- defs
defs = ["<defs>"]
for color in {CYAN, VIOLET, AMBER, EMERALD, SKY, ROSE, LINE}:
    defs.append(
        f'<marker id="arrow-{color[1:]}" viewBox="0 0 10 10" refX="8" refY="5" '
        f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
    )
defs.append("</defs>")

# ---------------------------------------------------------------- header
add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
add("".join(defs))

text(96, 110, "NewsAlpha", size=48, weight="700")
text(96, 154, "News-driven DeFi trading agent on Hedera", size=20, fill=MUTED)
text(
    96,
    196,
    "From a news headline to an audited on-chain trade — fully autonomous.",
    size=15,
    fill=CYAN,
    opacity=0.9,
)

# ---------------------------------------------------------------- stages
cards = [
    (120, CYAN, "INPUT", "01", "EQN News", [
        "real-time crypto feed",
        "channel 11",
        "polled every 1 second",
    ]),
    (465, VIOLET, "INTELLIGENCE", "02", "Market Intelligence", [
        "5 dimensions · 6 tools",
        "price · liquidity",
        "on-chain · macro",
    ]),
    (810, AMBER, "DECISION", "03", "Decision Engine", [
        "BUY / SELL / HOLD",
        "analyst + critic",
        "risk gates before trade",
    ]),
    (1155, EMERALD, "EXECUTION", "04", "Vault Execution", [
        "NewsAlphaVault",
        "SaucerSwap V2 on Hedera",
        "admin-set limits",
    ]),
    (1500, SKY, "AUDIT", "05", "HCS Audit", [
        "1 message per trade",
        "decision + execution",
        "Mirror Node / HashScan",
    ]),
]

CARD_Y, CARD_W, CARD_H = 300, 300, 350

for x, color, phase, number, title, lines in cards:
    text(x + 30, 270, phase, size=12, fill=color, weight="600", spacing=3)
    card(x, CARD_Y, CARD_W, CARD_H, color)
    text(x + 30, CARD_Y + 54, number, size=14, fill=color, opacity=0.65, weight="600")
    text(x + 30, CARD_Y + 132, title, size=22, weight="700")
    add(
        f'<rect x="{x + 30}" y="{CARD_Y + 154}" width="44" height="3" rx="1.5" '
        f'fill="{color}" fill-opacity="0.8"/>'
    )
    for i, line in enumerate(lines):
        text(x + 30, CARD_Y + 202 + i * 30, line, size=15, fill=MUTED)

for i in range(4):
    x = cards[i][0] + CARD_W + 9
    arrow(x, CARD_Y + CARD_H // 2, x + 27, CARD_Y + CARD_H // 2)

# ---------------------------------------------------------------- HOLD branch
arrow(960, CARD_Y + CARD_H, 960, 672, ROSE)
add(
    f'<rect x="750" y="672" width="420" height="54" rx="27" '
    f'fill="{ROSE}" fill-opacity="0.10" stroke="{ROSE}" '
    f'stroke-opacity="0.45" stroke-width="1.2"/>'
)
text(960, 705, "HOLD  ·  no trade, no HCS", size=14, fill=ROSE, weight="600", anchor="middle")

# ---------------------------------------------------------------- footer
note = "Admin funds the vault  ·  bot can only buy / sell  ·  agent holds no private key"
text(W // 2, 830, note, size=15, fill=MUTED, anchor="middle")

pill_data = [
    ("Foundry 20 passed", 172, EMERALD),
    ("SaucerSwap fork 3 passed", 214, EMERALD),
    ("Python 95 passed", 168, SKY),
    ("HCS live ✓", 138, VIOLET),
]
total = sum(w for _, w, _ in pill_data) + 12 * (len(pill_data) - 1)
px = (W - total) // 2
for label, width, color in pill_data:
    pill(px, 872, width, label, color)
    px += width + 12

svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
    f'viewBox="0 0 {W} {H}">\n' + "\n".join(parts) + "\n</svg>\n"
)

out = Path(__file__).resolve().parent / "newsalpha-flow.svg"
out.write_text(svg, encoding="utf-8")
print(f"wrote {out} ({len(svg):,} bytes)")
