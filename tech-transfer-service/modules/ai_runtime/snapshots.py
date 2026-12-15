"""Atomic in-process snapshots backed by PostgreSQL, with optional Redis wake-ups."""

from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

import redis

from config import settings
from db import get_cursor
from modules.ai_runtime import store
from modules.ai_runtime.schema import SCHEMA_VERSION, Configuration, content_hash
from modules.ai_runtime.security import RuntimeFailure

log = logging.getLogger(__name__)
CHANNEL = "nanshan:ai-runtime:versions"
_bound_version: ContextVar[int | None] = ContextVar("ai_runtime_version", default=None)
_execution: ContextVar[str | None] = ContextVar("ai_runtime_execution", default=None)


@dataclass(frozen=True)
class Snapshot:
    id: int
    digest: str
    config: Configuration


@contextmanager
def bind_version(version_id: int | None, execution_id: str | None = None):
    version_token = _bound_version.set(version_id)
    execution_token = _execution.set(execution_id)
    try:
        yield
    finally:
        _execution.reset(execution_token)
        _bound_version.reset(version_token)


def execution_id() -> str | None:
    return _execution.get()


class SnapshotCache:
    def __init__(self):
        self._lock = threading.Lock()
        self._active = None
        self._seen = 0.0
        self._error = None
        self._versions = OrderedDict()

    def get_version(self, version_id: int) -> Snapshot:
        with self._lock:
            cached = self._versions.get(version_id)
            if cached:
                self._versions.move_to_end(version_id)
                return cached
        row = store.version(version_id)
        if row["schema_version"] != SCHEMA_VERSION or content_hash(row["content"]) != row["content_hash"]:
            raise RuntimeFailure("configuration_integrity_error")
        checked = Snapshot(version_id, row["content_hash"], Configuration.model_validate(row["content"]))
        with self._lock:
            self._versions[version_id] = checked
            if len(self._versions) > 16:
                self._versions.popitem(last=False)
        return checked

    def refresh(self) -> None:
        try:
            version_id = store.active_version()
            if version_id is None:
                raise RuntimeFailure("configuration_missing")
            loaded = self.get_version(version_id)
        except Exception as exc:
            with self._lock:
                self._error = exc.category if isinstance(exc, RuntimeFailure) else "configuration_load_failed"
            return
        with self._lock:
            if self._active is None or loaded.id >= self._active.id:
                self._active = loaded
                self._seen = monotonic()
                self._error = None

    def current(self) -> Snapshot:
        with self._lock:
            if self._active is None or monotonic() - self._seen > settings.AI_RUNTIME_MAX_STALE_SECONDS:
                raise RuntimeFailure("configuration_unavailable")
            return self._active

    def select(self) -> Snapshot:
        current = self.current()
        version_id = _bound_version.get()
        if version_id is None or version_id == current.id:
            return current
        if version_id > current.id:
            self.refresh()
            if version_id > self.current().id:
                raise RuntimeFailure("configuration_version_not_active")
        return self.get_version(version_id)

    def status(self) -> tuple[int | None, str | None]:
        with self._lock:
            return self._active.id if self._active else None, self._error


cache = SnapshotCache()


def report_instance(instance: str, role: str, pid: int, version_id: int | None, error: str | None) -> None:
    with get_cursor(commit=True) as cur:
        cur.execute(
            """INSERT INTO ai_runtime_instance(id, role, pid, applied_version, last_error, synced_at)
               VALUES (%s, %s, %s, %s, %s, CASE WHEN %s::bigint IS NOT NULL AND %s::text IS NULL THEN now() END)
               ON CONFLICT (id) DO UPDATE SET heartbeat_at = now(), applied_version = EXCLUDED.applied_version,
                   last_error = EXCLUDED.last_error,
                   synced_at = CASE WHEN ai_runtime_instance.applied_version IS DISTINCT FROM EXCLUDED.applied_version
                                   THEN EXCLUDED.synced_at ELSE ai_runtime_instance.synced_at END
               WHERE ai_runtime_instance.role = EXCLUDED.role AND ai_runtime_instance.pid = EXCLUDED.pid""",
            (instance, role, pid, version_id, error, version_id, error),
        )


def _redis_client():
    return redis.Redis.from_url(settings.REDIS_URL, socket_timeout=0.5, socket_connect_timeout=0.3)


def notify(version_id: int, digest: str) -> None:
    import json

    if settings.REDIS_ENABLED:
        try:
            with _redis_client() as client:
                client.publish(CHANNEL, json.dumps({"eventId": uuid4().hex, "version": version_id, "hash": digest}))
        except (OSError, redis.RedisError, ValueError):
            log.warning("AI runtime version notification unavailable")


class RuntimeMonitor:
    def __init__(self, role: str):
        self.role = role
        self.instance = str(uuid4())
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="ai-runtime-sync", daemon=True)

    def _sync(self) -> None:
        cache.refresh()
        try:
            report_instance(self.instance, self.role, os.getpid(), *cache.status())
        except Exception:
            log.debug("AI runtime heartbeat unavailable")

    def _run(self) -> None:
        while not self.stop_event.is_set():
            if settings.REDIS_ENABLED:
                try:
                    with _redis_client() as client, client.pubsub(ignore_subscribe_messages=True) as subscriber:
                        subscriber.subscribe(CHANNEL)
                        while not self.stop_event.is_set():
                            subscriber.get_message(timeout=1.0)
                            self._sync()
                except (OSError, redis.RedisError, ValueError):
                    pass
            self._sync()
            self.stop_event.wait(1)

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=2)


def start_monitor(role: str) -> RuntimeMonitor | None:
    if not settings.AI_RUNTIME_ENABLED:
        return None
    monitor = RuntimeMonitor(role)
    monitor._sync()
    monitor.thread.start()
    return monitor
