"""Durable local queue for sanitized, unacknowledged model usage events."""

import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from app.llm_log import LOG_DIR


@contextmanager
def _database():
    path = Path(os.getenv("AI_LLM_USAGE_SPOOL") or LOG_DIR / "llm-usage.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=0.5)) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS usage_outbox (
                call_id TEXT PRIMARY KEY, event TEXT NOT NULL, revision INTEGER NOT NULL, ready_at REAL NOT NULL
            )"""
        )
        yield conn


def enqueue(event: dict, *, wait_seconds: float = 0) -> None:
    with _database() as conn:
        conn.execute(
            """INSERT INTO usage_outbox VALUES (?, ?, 1, ?)
               ON CONFLICT(call_id) DO UPDATE SET event=excluded.event, ready_at=excluded.ready_at,
                                                  revision=usage_outbox.revision+1""",
            (event["llmCallId"], json.dumps(event, ensure_ascii=False), time.time() + wait_seconds),
        )


def pending() -> list[dict]:
    with _database() as conn:
        rows = conn.execute(
            "SELECT revision, event FROM usage_outbox WHERE ready_at <= ? ORDER BY ready_at LIMIT 50", (time.time(),)
        ).fetchall()
    return [{"revision": revision, "event": json.loads(event)} for revision, event in rows]


def acknowledge(items: list[dict]) -> None:
    with _database() as conn:
        conn.executemany(
            "DELETE FROM usage_outbox WHERE call_id = ? AND revision = ?",
            [(item["llmCallId"], item["revision"]) for item in items],
        )
