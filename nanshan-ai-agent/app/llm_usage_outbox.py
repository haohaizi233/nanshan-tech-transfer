"""Durable local queue for sanitized, unacknowledged model usage events."""

import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

from app.llm_log import LOG_DIR

_health_lock = Lock()
_persistence_failures = 0
_last_write_failed = False


def record_write_health(*, failed: bool) -> None:
    global _persistence_failures, _last_write_failed
    with _health_lock:
        _persistence_failures += int(failed)
        _last_write_failed = failed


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
        conn.execute(
            "CREATE TABLE IF NOT EXISTS usage_outbox_health (name TEXT PRIMARY KEY, value REAL NOT NULL)"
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
        deleted = conn.executemany(
            "DELETE FROM usage_outbox WHERE call_id = ? AND revision = ?",
            [(item["llmCallId"], item["revision"]) for item in items],
        )
        if deleted.rowcount:
            conn.execute(
                "INSERT INTO usage_outbox_health VALUES ('last_sync', ?) "
                "ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                (time.time(),),
            )


def health() -> dict:
    with _health_lock:
        failures, write_failed = _persistence_failures, _last_write_failed
    metrics = {
        "status": "unavailable", "persistenceFailures": failures, "pending": None,
        "deferred": None, "oldestReadySeconds": None, "lastSuccessAt": None,
    }
    now = time.time()
    try:
        with _database() as conn:
            pending, oldest = conn.execute(
                "SELECT COUNT(*), MIN(ready_at) FROM usage_outbox WHERE ready_at <= ?", (now,)
            ).fetchone()
            deferred = conn.execute(
                "SELECT COUNT(*) FROM usage_outbox WHERE ready_at > ?", (now,)
            ).fetchone()[0]
            last_sync = conn.execute(
                "SELECT value FROM usage_outbox_health WHERE name = 'last_sync'"
            ).fetchone()
    except (OSError, sqlite3.Error):
        return metrics
    age = round(max(0, now - oldest), 1) if oldest is not None else None
    status = "unavailable" if write_failed else "degraded" if failures else "delayed" if age is not None and age >= 30 else "ok"
    return {
        **metrics, "status": status, "pending": pending, "deferred": deferred,
        "oldestReadySeconds": age, "lastSuccessAt": last_sync[0] if last_sync else None,
    }
