"""Phase P5-P8-R2 Batch G tests: compose least-privilege hardening, cross-process metrics & SBOM."""

from __future__ import annotations

from pathlib import Path

from core.observability import MetricsRegistry
from tools.generate_sbom import build_sbom, build_workspace_inventory

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_g01_compose_enforces_ai_least_privilege_and_log_rotation():
    compose_text = (REPO_ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert 'AI_ENFORCE_LEAST_PRIVILEGE: "true"' in compose_text
    assert "AI_DB_USER:" in compose_text
    assert "AI_DB_PASSWORD:" in compose_text
    assert "max-size:" in compose_text


def test_g02_prometheus_emits_cross_process_worker_queue_tasks():
    reg = MetricsRegistry()
    prom = reg.render_prometheus(
        worker_queue_counts={
            ("match_worker", "queued"): 3,
            ("embedding_worker", "succeeded"): 12,
        }
    )
    assert 'nanshan_worker_queue_tasks{worker="match_worker",status="queued"} 3' in prom
    assert 'nanshan_worker_queue_tasks{worker="embedding_worker",status="succeeded"} 12' in prom


def test_g03_sbom_generator_covers_all_four_packages():
    inv = build_workspace_inventory()
    assert set(inv["packages"].keys()) == {
        "tech-transfer-service",
        "nanshan-ai-agent",
        "nanshan-frontend",
        "nanshan-miniapp",
    }
    assert len(inv["packages"]["tech-transfer-service"]["dependencies"]) > 0
    assert len(inv["packages"]["nanshan-ai-agent"]["dependencies"]) > 0
    sbom = build_sbom([REPO_ROOT / "tech-transfer-service" / "requirements.lock.txt"])
    assert sbom["bomFormat"] == "CycloneDX"
    assert len(sbom["components"]) > 0
