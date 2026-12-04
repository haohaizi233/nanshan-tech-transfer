"""Phase P5-P8-R1 Batch E: 可观测性指标真实接线与 Trace ID 跨服务透传（E06）。"""

from __future__ import annotations

import json
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import db
from core.observability import metrics, set_current_trace_id


def _worker_count(worker: str, status: str) -> int:
    return metrics._worker_tasks.get((worker, status), 0)


def test_db_get_cursor_records_slow_query_metric(monkeypatch):
    fake_cur = MagicMock()
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur

    @contextmanager
    def fake_get_conn():
        yield fake_conn

    monkeypatch.setattr(db, "get_conn", fake_get_conn)
    monkeypatch.setattr(db, "_DB_SLOW_QUERY_MS", -1.0)
    before = metrics._db_slow_queries
    with db.get_cursor():
        pass
    assert metrics._db_slow_queries == before + 1

    monkeypatch.setattr(db, "_DB_SLOW_QUERY_MS", 10_000.0)
    with db.get_cursor():
        pass
    assert metrics._db_slow_queries == before + 1


def test_embedding_and_match_workers_record_worker_metrics():
    from modules.ai import embedding_worker
    from modules.transfer_ops import match_worker

    e_before = _worker_count("embedding_worker", "succeeded")
    with (
        patch.object(embedding_worker, "claim_next_embedding_jobs", return_value=[{"id": 1}]),
        patch.object(embedding_worker, "process_embedding_job", return_value={"jobId": 1, "status": "succeeded"}),
    ):
        embedding_worker.run_embedding_batch("w1")
    assert _worker_count("embedding_worker", "succeeded") == e_before + 1

    m_before = _worker_count("match_worker", "completed")
    with (
        patch.object(match_worker, "claim_next_match_tasks", return_value=[{"id": 9}]),
        patch.object(match_worker, "process_match_task", return_value={"id": 9, "status": "completed"}),
    ):
        match_worker.run_match_worker_once("w2")
    assert _worker_count("match_worker", "completed") == m_before + 1


def test_forward_to_agent_propagates_trace_id_and_records_ai_stage():
    from routes import ai as ai_routes

    captured: dict = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"cards": []}).encode("utf-8")

    def fake_urlopen(req, timeout=None):
        captured["trace"] = req.get_header("X-trace-id")
        return _Resp()

    set_current_trace_id("trace-abc12345")
    before = metrics._ai_stage_count.get("agent_forward", 0)
    empty_before = metrics._ai_empty_results
    with patch.object(ai_routes.urllib.request, "urlopen", fake_urlopen):
        result = ai_routes._forward_to_agent("找激光雷达成果")
    assert result == {"cards": []}
    assert captured["trace"] == "trace-abc12345"
    assert metrics._ai_stage_count.get("agent_forward", 0) == before + 1
    assert metrics._ai_empty_results == empty_before + 1
    set_current_trace_id("")
