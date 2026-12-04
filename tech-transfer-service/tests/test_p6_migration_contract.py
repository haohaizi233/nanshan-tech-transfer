"""Phase P6 migration 051 contract test."""

from __future__ import annotations

from pathlib import Path

from tools.ci_quality_gates import check_migrations


def test_p6_migration_051_exists_and_passes_sequence_gate():
    mig_dir = Path(__file__).resolve().parent.parent / "migrations" / "pg"
    ok, errors = check_migrations(mig_dir)
    assert ok, f"Migration gate errors: {errors}"
    sql = (mig_dir / "051_phase_p6_ai_hybrid_retrieval.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS ai_embedding_record" in sql
    assert "CREATE TABLE IF NOT EXISTS ai_retrieval_eval_snapshot" in sql
