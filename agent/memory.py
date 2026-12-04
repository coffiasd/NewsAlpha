"""Lightweight SQLite decision memory.

The first version uses it for:
- audit/replay
- a short cooldown to avoid firing multiple trades off the same news burst
- optional outcome backfill for later calibration

It is deliberately not a vector database or an online-learning system.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .schemas import Decision, NewsEvent


class DecisionMemory:
    def __init__(self, db_path: str = ":memory:") -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(db_path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS decisions (
                decision_id TEXT PRIMARY KEY,
                asset TEXT NOT NULL,
                action TEXT NOT NULL,
                score REAL NOT NULL,
                confidence REAL NOT NULL,
                size_usd REAL NOT NULL,
                news_id TEXT,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
            """
        )
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS outcomes (
                decision_id TEXT NOT NULL,
                horizon TEXT NOT NULL,
                pnl_pct REAL NOT NULL,
                recorded_at TEXT NOT NULL,
                PRIMARY KEY (decision_id, horizon)
            )
            """
        )
        self._connection.commit()

    def record(self, decision: Decision, event: NewsEvent) -> None:
        self._connection.execute(
            """
            INSERT OR REPLACE INTO decisions
            (decision_id, asset, action, score, confidence, size_usd,
             news_id, created_at, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decision.decision_id,
                decision.asset,
                decision.action.value,
                decision.score,
                decision.confidence,
                decision.size_usd,
                event.news_id,
                decision.created_at.isoformat(),
                json.dumps(decision.model_dump(mode="json"), ensure_ascii=False),
            ),
        )
        self._connection.commit()

    def recent(self, asset: str, limit: int = 5) -> List[Dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT decision_id, asset, action, score, confidence, size_usd,
                   news_id, created_at
            FROM decisions
            WHERE asset = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (asset.upper(), limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def last_decision(self, asset: str) -> Optional[Dict[str, Any]]:
        rows = self.recent(asset.upper(), limit=1)
        return rows[0] if rows else None

    def in_cooldown(self, asset: str, seconds: int) -> bool:
        rows = self._connection.execute(
            """
            SELECT action, created_at
            FROM decisions
            WHERE asset = ? AND action IN ('BUY', 'SELL')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (asset.upper(),),
        ).fetchall()
        if not rows:
            return False
        last = dict(rows[0])
        try:
            created_at = datetime.fromisoformat(last["created_at"])
        except (TypeError, ValueError):
            return False
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - created_at.astimezone(timezone.utc)).total_seconds()
        return age < seconds

    def record_outcome(self, decision_id: str, horizon: str, pnl_pct: float) -> None:
        self._connection.execute(
            """
            INSERT OR REPLACE INTO outcomes
            (decision_id, horizon, pnl_pct, recorded_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                decision_id,
                horizon,
                pnl_pct,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()
