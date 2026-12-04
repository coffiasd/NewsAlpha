#!/usr/bin/env python3
"""NewsAlpha - Step 1: EQN News collector (v1).

Two concurrent sources, configured via .env:

1. REST poller (primary for a specific channel, e.g. 11 = major / 加密重大行情)
   GET https://api.eqn.news/public/v1/news?channel=major&limit=20
   Polls once per second (REST limit is 10 req/s), dedupes by story `no`,
   and prints every new story.

2. Public WebSocket (main feed, optional)
   wss://api.eqn.news/public/ws
   Sends a plain-text "ping" every 30 s, reconnects with exponential backoff.

The public WebSocket only carries the main feed, which is why channel 11
(major) is fetched over REST.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List

import websockets
from dotenv import load_dotenv

load_dotenv()


def env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# Project alias -> EQN channel key (https://eqn.news/api-docs#channels)
CHANNEL_ALIASES = {"11": "major"}  # 11 = 加密重大行情
CHANNEL_NAMES = {
    "main": "方程式新闻",
    "tradfi": "方程式财经",
    "binance": "币安公告",
    "korea": "韩所监控",
    "pricechange": "价格异动",
    "oi": "OI价格异动",
    "major": "加密重大行情",
    "tier2": "二线交易所",
    "tier3": "三线交易所",
    "alpha": "币安Alpha",
    "cz": "CZ&何一",
    "elon": "马斯克重要推文",
    "earn": "理财提醒",
    "hl": "Hyperliquid",
    "tfmoves": "美股重大行情",
}

RAW_CHANNEL = os.getenv("EQN_CHANNEL", "11").strip()
CHANNEL = CHANNEL_ALIASES.get(RAW_CHANNEL.lower(), RAW_CHANNEL.lower())

REST_URL = os.getenv("EQN_REST_URL", "https://api.eqn.news/public/v1/news")
POLL_INTERVAL = float(os.getenv("EQN_POLL_INTERVAL", "1"))
POLL_LIMIT = int(os.getenv("EQN_POLL_LIMIT", "20"))
ENABLE_POLL = env_bool("EQN_ENABLE_POLL", True)

WS_URL = os.getenv("EQN_WS_URL", "wss://api.eqn.news/public/ws")
PING_INTERVAL = float(os.getenv("EQN_PING_INTERVAL", "30"))
RECONNECT_MAX = float(os.getenv("EQN_RECONNECT_MAX", "30"))
ENABLE_WS = env_bool("EQN_ENABLE_WS", True)

LOG_RAW = env_bool("EQN_LOG_RAW", False)
USER_AGENT = "NewsAlpha/0.1 (+https://eqn.news/api)"


def log(message: str) -> None:
    print(message, flush=True)


def format_timestamp(value: Any) -> str:
    """EQN timestamps are Unix seconds (WS) or ISO strings (REST)."""
    if isinstance(value, str):
        return value
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    except (TypeError, ValueError):
        return str(value)


# --------------------------------------------------------------------------- #
# REST poller (channel 11 / major)
# --------------------------------------------------------------------------- #
def fetch_news(channel: str, limit: int) -> List[Dict[str, Any]]:
    url = f"{REST_URL}?channel={channel}&limit={limit}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.load(response)
    return payload.get("items", [])


def print_story(story: Dict[str, Any]) -> None:
    title = story.get("zh") or story.get("en") or "-"
    coins = ",".join(story.get("coins") or []) or "-"
    log(
        f"[{CHANNEL}] {format_timestamp(story.get('time'))} #{story.get('no')} "
        f"source={story.get('source', '-')} coins={coins}\n"
        f"       {title}\n"
        f"       {story.get('url') or '-'}"
    )
    if LOG_RAW:
        log(f"[raw] {json.dumps(story, ensure_ascii=False)}")


async def poll_channel() -> None:
    seen: set = set()
    while True:
        try:
            stories = await asyncio.to_thread(fetch_news, CHANNEL, POLL_LIMIT)
            # API returns newest first; print oldest -> newest.
            for story in reversed(stories):
                no = story.get("no")
                if no in seen:
                    continue
                seen.add(no)
                print_story(story)
            if len(seen) > 10_000:
                seen.clear()  # long-running safety valve
        except urllib.error.HTTPError as exc:
            log(f"[{CHANNEL}] http error {exc.code}: {exc.reason}")
            await asyncio.sleep(5)
            continue
        except Exception as exc:
            log(f"[{CHANNEL}] poll error: {type(exc).__name__}: {exc}")
            await asyncio.sleep(5)
            continue
        await asyncio.sleep(POLL_INTERVAL)


# --------------------------------------------------------------------------- #
# WebSocket (main feed only)
# --------------------------------------------------------------------------- #
def print_frame(raw: str) -> None:
    if raw == "pong":
        return
    try:
        news = json.loads(raw)
    except json.JSONDecodeError:
        log(f"[ws] non-JSON frame: {raw}")
        return

    title = news.get("news_title", "-")
    coins = ",".join(news.get("coins_included") or []) or "-"
    log(
        f"[ws] {format_timestamp(news.get('timestamp'))} "
        f"source={news.get('source_name', '-')} coins={coins}\n"
        f"     {title}\n"
        f"     {news.get('url') or '-'}"
    )
    if LOG_RAW:
        log(f"[raw] {json.dumps(news, ensure_ascii=False)}")


async def send_ping(ws) -> None:
    while True:
        await asyncio.sleep(PING_INTERVAL)
        await ws.send("ping")


async def run_websocket() -> None:
    backoff = 1.0
    while True:
        try:
            async with websockets.connect(
                WS_URL,
                open_timeout=10,
                ping_interval=None,  # EQN uses app-level "ping"/"pong"
            ) as ws:
                log(f"[ws] connected: {WS_URL}")
                backoff = 1.0
                ping_task = asyncio.create_task(send_ping(ws))
                try:
                    async for raw in ws:
                        print_frame(raw if isinstance(raw, str) else raw.decode())
                finally:
                    ping_task.cancel()
                    await asyncio.gather(ping_task, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except websockets.ConnectionClosed as exc:
            log(f"[ws] closed: code={exc.code} reason={exc.reason or '-'}")
            if exc.code == 1012:  # service restarting
                backoff = 1.0
        except Exception as exc:
            log(f"[ws] error: {type(exc).__name__}: {exc}")

        delay = min(backoff, RECONNECT_MAX) + random.uniform(0, 0.5)
        log(f"[ws] reconnecting in {delay:.1f}s")
        await asyncio.sleep(delay)
        backoff = min(backoff * 2, RECONNECT_MAX)


# --------------------------------------------------------------------------- #
async def run_forever() -> None:
    tasks = []
    if ENABLE_POLL:
        tasks.append(poll_channel())
    if ENABLE_WS:
        tasks.append(run_websocket())
    if not tasks:
        log("[config] nothing enabled (EQN_ENABLE_POLL / EQN_ENABLE_WS both false)")
        return
    await asyncio.gather(*tasks)


def main() -> None:
    channel_name = CHANNEL_NAMES.get(CHANNEL, CHANNEL)
    log(f"[config] channel={RAW_CHANNEL} -> {CHANNEL} ({channel_name})")
    log(
        f"[config] poll={ENABLE_POLL} interval={POLL_INTERVAL}s limit={POLL_LIMIT} | "
        f"ws={ENABLE_WS}"
    )
    try:
        asyncio.run(run_forever())
    except KeyboardInterrupt:
        log("\n[main] stopped by user")


if __name__ == "__main__":
    main()
