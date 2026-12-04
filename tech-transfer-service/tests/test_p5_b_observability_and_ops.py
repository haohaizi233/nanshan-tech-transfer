"""P5-B (B01-B06)：依赖/CI 门禁、Prometheus 指标、Trace ID、并发基准压测与 PG 索引测试。"""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.observability import metrics, normalize_route_label, resolve_trace_id, sanitize_metric_label
from tools.ci_quality_gates import check_migrations, check_secrets
from tools.generate_sbom import build_sbom
from tools.load_benchmark import run_benchmark

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TestP5BObservabilityAndOps:
    def test_metric_label_sanitization_and_route_normalization(self):
        assert normalize_route_label("/api/tech-transfer/v1/files/12345") == "/api/tech-transfer/v1/files/:id"
        assert (
            normalize_route_label("/api/items/11111111-2222-3333-4444-555555555555/detail?access_token=sec")
            == "/api/items/:id/detail"
        )
        for bad_key in ("user_id", "phone", "email", "token", "prompt", "password"):
            with pytest.raises(ValueError):
                sanitize_metric_label(bad_key, "sensitive")

    def test_trace_id_propagation_and_protected_metrics_endpoint(self, monkeypatch):
        from app import app

        monkeypatch.setenv("INTERNAL_HEALTH_KEY", "internal-obs-secret")
        with patch("db.init_pool"), patch("db.close_pool"):
            with TestClient(app) as client:
                live = client.get("/health/live", headers={"X-Trace-Id": "trace-abc-123456"})
                assert live.status_code == 200
                assert live.headers.get("x-trace-id") == "trace-abc-123456"

                # Unauthenticated /metrics must fail closed
                denied = client.get("/metrics")
                assert denied.status_code in (401, 403)

                # Internal health key gets Prometheus exposition
                metrics.record_worker_task("ai-chat-worker", "succeeded")
                metrics.record_ai_stage("rerank", 0.12)
                ok = client.get("/metrics", headers={"X-Internal-Health-Key": "internal-obs-secret"})
                assert ok.status_code == 200
                assert "nanshan_http_requests_total" in ok.text
                assert "nanshan_worker_tasks_total" in ok.text
                assert "nanshan_ai_stage_duration_seconds_count" in ok.text

    def test_resolve_trace_id_supports_w3c_traceparent(self):
        tid = resolve_trace_id({"traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"})
        assert tid == "4bf92f3577b34da6a3ce929d0e0e4736"

    def test_ci_gates_sbom_and_migration_050(self):
        ok_mig, mig_err = check_migrations(REPO_ROOT / "tech-transfer-service" / "migrations" / "pg")
        assert ok_mig, mig_err
        ok_sec, sec_err = check_secrets(REPO_ROOT)
        assert ok_sec, sec_err
        sbom = build_sbom([REPO_ROOT / "tech-transfer-service" / "requirements.lock.txt"])
        assert sbom["bomFormat"] == "CycloneDX"
        assert len(sbom["components"]) >= 20
        sql = (
            REPO_ROOT / "tech-transfer-service" / "migrations" / "pg" / "050_phase_p5_b_pg_perf_indexes.sql"
        ).read_text(encoding="utf-8")
        assert "CREATE INDEX IF NOT EXISTS idx_achievement_pub_active_updated" in sql

    def test_load_benchmark_with_testclient(self):
        from app import app

        with patch("db.init_pool"), patch("db.close_pool"):
            with TestClient(app) as client:
                report = run_benchmark(lambda: client.get("/health/live").status_code, concurrency=4, total_requests=20)
        assert report["totalRequests"] == 20
        assert report["errors"] == 0
        assert report["qps"] > 0
        assert report["p95Ms"] >= report["p50Ms"]
        json.dumps(report)
