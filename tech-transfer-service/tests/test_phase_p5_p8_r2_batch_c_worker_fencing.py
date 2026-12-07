"""Phase P5-P8-R2 Batch C: Worker fencing token、取消无副作用、原子幂等与通知并发限频测试。"""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from core.errors import BizError
from core.resource_scope import ResourceScope
from modules.ai import embedding_worker
from modules.transfer_ops import match_worker
from modules.transfer_ops import service as transfer_svc


def test_c01_match_worker_fencing_blocks_stale_worker_and_suppresses_notification(monkeypatch):
    notified: list[tuple] = []
    executed_sqls: list[str] = []

    class _FencedOutCur:
        def execute(self, sql, params=()):
            executed_sqls.append(sql)

        def fetchone(self):
            # Simulate task cancelled or reclaimed by Worker B -> UPDATE ... RETURNING * yields None
            return None

    @contextmanager
    def _fake_cur(commit=False):
        yield _FencedOutCur()

    monkeypatch.setattr(match_worker, "get_cursor", _fake_cur)
    monkeypatch.setattr(
        match_worker,
        "_load_source_and_candidates",
        lambda cur, st, sid: (
            {"id": sid, "title": "激光雷达", "owner_user_id": 10},
            [{"id": 99, "title": "激光雷达需求", "status": "published", "deleted_at": None, "owner_user_id": 20}],
        ),
    )
    monkeypatch.setattr(match_worker, "dispatch_transfer_notification", lambda *a, **kw: notified.append(a))

    res = match_worker.process_match_task(
        {
            "id": 7,
            "source_type": "achievement",
            "source_id": 11,
            "worker_id": "worker-a",
            "execution_version": 1,
            "actor_user_id": 10,
        }
    )
    assert res["status"] == "fenced_out"
    assert notified == []
    assert any("execution_version = %s" in s and "COALESCE(worker_id, '') = %s" in s for s in executed_sqls)


def test_c01_embedding_worker_fencing_rolls_back_stale_write(monkeypatch):
    executed_sqls: list[str] = []

    class _FencedEmbCur:
        def __init__(self):
            self._sql = ""

        def execute(self, sql, params=()):
            self._sql = sql
            executed_sqls.append(sql)

        def fetchone(self):
            if "SELECT content_hash, status FROM ai_embedding_record" in self._sql:
                return None
            if "information_schema.columns" in self._sql:
                return None
            if "UPDATE ai_embedding_job" in self._sql:
                # Worker B already bumped execution_version -> fencing fails
                return None
            return None

    @contextmanager
    def _fake_cur(commit=False):
        yield _FencedEmbCur()

    monkeypatch.setattr(embedding_worker, "get_cursor", _fake_cur)
    monkeypatch.setattr(
        embedding_worker,
        "_load_entity",
        lambda cur, et, eid: {"id": eid, "title": "量子芯片", "status": "published", "deleted_at": None},
    )

    res = embedding_worker.process_embedding_job(
        {"id": 3, "entity_type": "achievement", "entity_id": 101, "worker_id": "worker-old", "execution_version": 1}
    )
    assert res["status"] == "fenced_out"
    assert any("ROLLBACK TO SAVEPOINT sp_emb_fence" in s for s in executed_sqls)


def test_c03_create_or_get_match_task_uses_on_conflict_and_rejects_digest_mismatch(monkeypatch):
    executed_sqls: list[str] = []

    class _IdemCur:
        def __init__(self, *, race_existing: dict | None = None):
            self._sql = ""
            self._select_calls = 0
            self.race_existing = race_existing

        def execute(self, sql, params=()):
            self._sql = sql
            executed_sqls.append(sql)

        def fetchone(self):
            if "INSERT INTO bidirectional_match_task" in self._sql:
                # Simulate ON CONFLICT DO NOTHING returning no row
                return None
            if "SELECT * FROM bidirectional_match_task" in self._sql:
                self._select_calls += 1
                # First SELECT misses; second SELECT (after ON CONFLICT DO NOTHING) sees racing row
                return self.race_existing if self._select_calls >= 2 else None
            return None

    @contextmanager
    def _fake_cur_same(commit=False):
        digest = transfer_svc._match_task_digest("achievement", 55, 1)
        yield _IdemCur(
            race_existing={
                "id": 42,
                "idempotency_key": "k-1",
                "source_type": "achievement",
                "source_id": 55,
                "org_id": 1,
                "status": "queued",
                "matched_count": 0,
                "request_digest": digest,
            }
        )

    monkeypatch.setattr(
        transfer_svc,
        "resolve_transfer_scope",
        lambda actor: ResourceScope(user_id=1, data_scope="org", organization_ids=(1,), is_platform_wide=False),
    )
    monkeypatch.setattr(transfer_svc, "verify_linked_content", lambda *a, **kw: {"id": 55, "org_id": 1})
    monkeypatch.setattr(transfer_svc, "get_cursor", _fake_cur_same)

    res = transfer_svc.create_or_get_match_task({"userId": 1}, "achievement", 55, "k-1")
    assert res["reused"] is True
    assert res["id"] == 42
    assert any("ON CONFLICT (idempotency_scope, idempotency_key) DO NOTHING" in s for s in executed_sqls)

    @contextmanager
    def _fake_cur_conflict(commit=False):
        yield _IdemCur(
            race_existing={
                "id": 42,
                "idempotency_key": "k-1",
                "source_type": "achievement",
                "source_id": 99,
                "org_id": 1,
                "status": "queued",
                "matched_count": 0,
                "request_digest": "other-digest",
            }
        )

    monkeypatch.setattr(transfer_svc, "get_cursor", _fake_cur_conflict)
    with pytest.raises(BizError) as exc:
        transfer_svc.create_or_get_match_task({"userId": 1}, "achievement", 55, "k-1")
    assert exc.value.http_status == 409


def test_c04_dispatch_transfer_notification_enforces_atomic_daily_quota(monkeypatch):
    class _QuotaCur:
        def __init__(self, *, quota_ok: bool):
            self.quota_ok = quota_ok
            self._sql = ""
            self.rollbacks = 0

        def execute(self, sql, params=()):
            self._sql = sql
            if "ROLLBACK TO SAVEPOINT sp_notif_quota" in sql:
                self.rollbacks += 1

        def fetchone(self):
            if "FROM notification_preference" in self._sql:
                return {
                    "allow_match_alerts": True,
                    "allow_followup_reminders": True,
                    "daily_cap": 2,
                    "quiet_hours_start": None,
                    "quiet_hours_end": None,
                }
            if "FROM notification_inbox" in self._sql:
                return None
            if "INSERT INTO notification_daily_quota" in self._sql:
                return {"sent_count": 2} if self.quota_ok else None
            return None

    monkeypatch.setattr(transfer_svc, "emit_notification", lambda *a, **kw: {"created": True})

    ok, reason = transfer_svc.dispatch_transfer_notification(
        _QuotaCur(quota_ok=True),
        10,
        alert_category="match_alert",
        event_type="bidirectional_match.completed",
        source_type="achievement",
        source_id=1,
        title="t",
        event_key="k-ok",
        current_hour=10,
    )
    assert (ok, reason) == (True, "dispatched")

    cur_over = _QuotaCur(quota_ok=False)
    ok2, reason2 = transfer_svc.dispatch_transfer_notification(
        cur_over,
        10,
        alert_category="match_alert",
        event_type="bidirectional_match.completed",
        source_type="achievement",
        source_id=1,
        title="t",
        event_key="k-cap",
        current_hour=10,
    )
    assert (ok2, reason2) == (False, "daily_cap_reached")
    assert cur_over.rollbacks == 1
