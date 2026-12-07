"""Phase P5-P8-R1 Batch G: 全链路零孤岛接线静态与入口校验（G02）。"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def test_p5_p8_core_capabilities_have_production_call_sites():
    agent_main = _read("nanshan-ai-agent/app/main.py")
    assert "HybridRetrievalEngine" in agent_main
    assert "query_graph_augmented_recall" in agent_main

    match_worker = _read("tech-transfer-service/modules/transfer_ops/match_worker.py")
    assert "compute_bidirectional_matches" in match_worker
    assert "record_worker_task" in match_worker

    transfer_service = _read("tech-transfer-service/modules/transfer_ops/service.py")
    assert "should_dispatch_notification" in transfer_service

    chat_runner = _read("tech-transfer-service/modules/ai/chat_runner.py")
    assert "record_worker_task" in chat_runner

    eval_worker = _read("tech-transfer-service/modules/ai/worker.py")
    assert "record_worker_task" in eval_worker

    embedding_worker = _read("tech-transfer-service/modules/ai/embedding_worker.py")
    assert "record_worker_task" in embedding_worker

    ai_routes = _read("tech-transfer-service/routes/ai.py")
    assert "record_ai_stage" in ai_routes

    db_mod = _read("tech-transfer-service/db.py")
    assert "record_db_slow_query" in db_mod

    log_view = _read("nanshan-frontend/src/views/admin/LogView.vue")
    assert "useAdminListPage" in log_view
