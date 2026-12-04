"""Phase R7：迁移链全新库重放 + Schema Gate 真实结构 + /health/version 真实版本证明。

测试先行（复现已登记缺陷）：
- 011 `'public.organization_membership'::regclass` 全新库失败 → 需 to_regclass；
- 014 backfill UndefinedColumn；
- 005 admin 种子依赖 dev-user-001 id=1（全新库无此用户时 FK 崩溃）。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg2
import pytest

from modules.security.schema_gate import REQUIRED_APPLICATION_SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PG_DSN = os.getenv("SMS_TEST_POSTGRES_DSN") or (
    "postgresql://postgres:postgres123@127.0.0.1:5432/postgres" if os.getenv("SMS_TEST_POSTGRES") == "1" else None
)
MIGRATION_DIR = ROOT / "migrations" / "pg"


@pytest.fixture
def fresh_db():
    """全新（空）数据库，重放迁移链用；测试后销毁。"""
    if not PG_DSN:
        pytest.skip("SMS_TEST_POSTGRES not configured")
    admin = psycopg2.connect(PG_DSN)
    admin.autocommit = True
    name = f"mig_replay_{uuid.uuid4().hex[:10]}"
    with admin.cursor() as cur:
        cur.execute(f'CREATE DATABASE "{name}"')
    admin.close()
    base = PG_DSN.rsplit("/", 1)[0]
    conn = psycopg2.connect(f"{base}/{name}")
    try:
        yield conn
    finally:
        conn.close()
        admin = psycopg2.connect(PG_DSN)
        admin.autocommit = True
        with admin.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.close()


def test_migration_chain_replays_cleanly_on_fresh_database(fresh_db):
    """迁移链必须能在全新库从零执行（无 regclass 崩溃 / UndefinedColumn / 种子 FK 崩溃）。

    冒烟脚本（003_smoke_test.sql，ROLLBACK 型验证脚本）不属 schema 变更，不入链。
    """
    from tools.apply_pg_migrations import actual_schema_version, apply_migrations, discover_migrations

    results = apply_migrations(fresh_db, MIGRATION_DIR, log=lambda *_: None)
    failed = [r for r in results if r["status"] == "failed"]
    assert not failed, f"全新库重放失败: {failed}"
    assert all(r["status"] == "applied" for r in results), f"存在未执行迁移: {results}"
    chain = discover_migrations(MIGRATION_DIR)
    assert len(results) == len(chain)
    assert all("smoke" not in name.lower() for _, name in ((r["version"], r["name"]) for r in results))
    assert actual_schema_version(fresh_db) == chain[-1][0]


def test_migration_ledger_records_real_versions(fresh_db):
    """R7.2：可审计迁移台账（version/checksum/applied_at）必须真实记录，不伪造版本号。"""
    from tools.apply_pg_migrations import actual_schema_version, apply_migrations, discover_migrations

    apply_migrations(fresh_db, MIGRATION_DIR, log=lambda *_: None)
    with fresh_db.cursor() as cur:
        cur.execute("SELECT version, name, checksum, ok FROM public.schema_migrations ORDER BY version")
        rows = cur.fetchall()
    chain = discover_migrations(MIGRATION_DIR)
    assert rows == sorted(
        (version, file.name, hashlib.sha256(file.read_bytes()).hexdigest(), True) for version, file in chain
    )
    # 幂等：重放跳过已应用迁移
    from tools.apply_pg_migrations import apply_migrations as again

    results = again(fresh_db, MIGRATION_DIR, log=lambda *_: None)
    assert all(r["status"] == "skipped" for r in results)
    assert actual_schema_version(fresh_db) == chain[-1][0]


def test_migration_upgrade_from_046_preserves_history(fresh_db, tmp_path):
    from tools.apply_pg_migrations import actual_schema_version, apply_migrations, discover_migrations

    chain = discover_migrations(MIGRATION_DIR)
    for version, file in chain:
        if int(version) <= 46:
            shutil.copy2(file, tmp_path / file.name)
    apply_migrations(fresh_db, tmp_path, log=lambda *_: None)
    assert actual_schema_version(fresh_db) == "046"
    with fresh_db, fresh_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (user_no) VALUES ('P4R3-UPGRADE') RETURNING id")
        user_id = cur.fetchone()[0]
        cur.execute("INSERT INTO admin_user_role (user_id, role_code) VALUES (%s, 'auditor')", (user_id,))
        cur.execute(
            "INSERT INTO ai_chat_turn (user_id, turn_id, recommendation_id, user_message, status, cards) "
            "VALUES (%s, 'historical', 'rec-historical', 'historical request', 'succeeded', '[]')",
            (user_id,),
        )

    results = apply_migrations(fresh_db, MIGRATION_DIR, log=lambda *_: None)
    assert [r["status"] for r in results] == ["skipped" if int(v) <= 46 else "applied" for v, _ in chain]
    assert actual_schema_version(fresh_db) == chain[-1][0]
    assert _gate(fresh_db)["ok"]
    with fresh_db.cursor() as cur:
        cur.execute(
            "SELECT u.user_no, a.role_code, a.authorization_version, t.recommendation_id, t.cards "
            "FROM app_user u JOIN admin_user_role a ON a.user_id = u.id "
            "JOIN ai_chat_turn t ON t.user_id = u.id WHERE u.id = %s",
            (user_id,),
        )
        assert cur.fetchone() == ("P4R3-UPGRADE", "auditor", 1, "rec-historical", [])
        cur.execute("SELECT count(*) FROM ai_recommendation_impression")
        assert cur.fetchone() == (0,)


def test_checksum_drift_blocks_replay_without_updating_applied_record(migrated_db, tmp_path):
    from tools.apply_pg_migrations import apply_migrations, discover_migrations

    version, source = discover_migrations(MIGRATION_DIR)[-1]
    (tmp_path / source.name).write_bytes(source.read_bytes() + b"\n-- isolated checksum drift")
    with pytest.raises(RuntimeError, match="checksum"):
        apply_migrations(migrated_db, tmp_path)
    with migrated_db.cursor() as cur:
        cur.execute("SELECT version, checksum, ok FROM schema_migrations WHERE name=%s", (source.name,))
        assert cur.fetchone() == (version, hashlib.sha256(source.read_bytes()).hexdigest(), True)


def test_migration_cli_fails_and_can_recover_after_rollback(fresh_db, tmp_path):
    migration = tmp_path / "001_test.sql"
    migration.write_text("CREATE TABLE migration_probe(id INTEGER); SELECT 1 / 0;", encoding="utf-8")
    command = [sys.executable, str(ROOT / "tools" / "apply_pg_migrations.py"), "--dir", str(tmp_path)]
    # psycopg2 的 connection.dsn 会把密码脱敏成 xxx，不能传给子进程用于连接。
    cli_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{fresh_db.info.dbname}"
    env = {**os.environ, "MIGRATIONS_PG_DSN": cli_dsn}
    failed = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert failed.returncode != 0
    assert "DivisionByZero" in failed.stderr
    with fresh_db.cursor() as cur:
        cur.execute("SELECT to_regclass('public.migration_probe'), ok FROM schema_migrations")
        assert cur.fetchone() == (None, False)
    fresh_db.rollback()

    migration.write_text("CREATE TABLE migration_probe(id INTEGER);", encoding="utf-8")
    retried = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert retried.returncode == 0, retried.stderr
    with fresh_db.cursor() as cur:
        cur.execute("SELECT to_regclass('public.migration_probe')::text, ok FROM schema_migrations")
        assert cur.fetchone() == ("migration_probe", True)


# ---------------------------------------------------------------------------
# R7.1 Schema Gate 真实结构校验（列/约束定义/索引有效性，非仅名称）
# ---------------------------------------------------------------------------


@pytest.fixture
def migrated_db(fresh_db):
    """已完整重放迁移链的全新库。"""
    from tools.apply_pg_migrations import apply_migrations

    apply_migrations(fresh_db, MIGRATION_DIR, log=lambda *_: None)
    return fresh_db


def _gate(conn) -> dict:
    from modules.security.schema_gate import check_required_application_schema

    with conn.cursor() as cur:
        return check_required_application_schema(cur)


def test_schema_gate_passes_on_fully_migrated_fresh_database(migrated_db):
    """全新库重放 001..047 后，应用 Schema Gate（047）必须真实通过（零缺失/零无效）。"""
    res = _gate(migrated_db)
    assert res["ok"] is True, res
    assert res["required_version"] == REQUIRED_APPLICATION_SCHEMA_VERSION
    for key in ("missing_columns", "missing_constraints", "invalid_constraints", "missing_indexes", "invalid_indexes"):
        assert res[key] == [], f"{key}={res[key]}"


def test_schema_gate_rejects_missing_column(migrated_db):
    """缺列（如 product_event.metadata 被删）时门禁必须拒绝，不得静默通过。"""
    with migrated_db.cursor() as cur:
        cur.execute("ALTER TABLE product_event DROP COLUMN metadata")
    migrated_db.commit()
    res = _gate(migrated_db)
    assert res["ok"] is False
    assert "product_event.metadata" in res["missing_columns"]


def test_schema_gate_rejects_wrong_constraint_definition(migrated_db):
    """同名约束定义不符（弱化 CHECK）或类型不符时，门禁按「真实定义」拒绝——非仅名称匹配。"""
    with migrated_db.cursor() as cur:
        cur.execute("ALTER TABLE ai_chat_turn DROP CONSTRAINT ck_ai_chat_turn_status")
        cur.execute("ALTER TABLE ai_chat_turn ADD CONSTRAINT ck_ai_chat_turn_status CHECK (status IN ('running'))")
        cur.execute("ALTER TABLE ai_chat_turn DROP CONSTRAINT uq_ai_chat_turn_user_turn")
        cur.execute("ALTER TABLE ai_chat_turn ADD CONSTRAINT uq_ai_chat_turn_user_turn CHECK (turn_id IS NOT NULL)")
    migrated_db.commit()
    res = _gate(migrated_db)
    assert res["ok"] is False
    assert any("ck_ai_chat_turn_status" in it and "definition_mismatch" in it for it in res["invalid_constraints"]), res
    assert any("uq_ai_chat_turn_user_turn" in it and "type=" in it for it in res["invalid_constraints"]), res


def test_schema_gate_rejects_invalid_index(migrated_db):
    """坏索引（indisvalid=false）时门禁必须拒绝。"""
    with migrated_db.cursor() as cur:
        try:
            cur.execute(
                "UPDATE pg_index SET indisvalid = false WHERE indexrelid = to_regclass('idx_product_event_created_at')"
            )
        except Exception as exc:  # 非超级用户无法改 pg_index
            migrated_db.rollback()
            pytest.skip(f"需要超级用户模拟坏索引: {type(exc).__name__}")
    migrated_db.commit()
    res = _gate(migrated_db)
    assert res["ok"] is False
    assert "product_event.idx_product_event_created_at" in res["invalid_indexes"], res


def test_read_actual_schema_version_never_fabricates(fresh_db):
    """R7.2：无迁移台账 → None（绝不伪造）；重放后 → 真实台账版本。"""
    from modules.security.schema_gate import read_actual_schema_version

    with fresh_db.cursor() as cur:
        assert read_actual_schema_version(cur) is None
    from tools.apply_pg_migrations import apply_migrations, discover_migrations

    apply_migrations(fresh_db, MIGRATION_DIR, log=lambda *_: None)
    with fresh_db.cursor() as cur:
        assert read_actual_schema_version(cur) == discover_migrations(MIGRATION_DIR)[-1][0]


# ---------------------------------------------------------------------------
# R7.2 GET /health/version 真实版本契约
# ---------------------------------------------------------------------------

_EXPECTED_VERSION_KEYS = {
    "buildCommit",
    "requiredSchemaVersion",
    "actualSchemaVersion",
    "schemaCompatible",
    "buildTime",
}


def test_health_version_reports_real_ledger_and_compat(monkeypatch):
    """有真实台账且结构兼容 → 各字段如实映射，requiredSchemaVersion=047，不伪造。"""
    import modules.security.schema_gate as sg

    monkeypatch.setattr(sg, "read_actual_schema_version", lambda cur=None: "047")
    monkeypatch.setattr(sg, "check_required_application_schema", lambda cur=None: {"ok": True})
    from fastapi.testclient import TestClient

    from app import app

    resp = TestClient(app).get("/health/version")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    data = body["data"]
    assert set(data.keys()) == _EXPECTED_VERSION_KEYS
    assert data["requiredSchemaVersion"] == sg.REQUIRED_APPLICATION_SCHEMA_VERSION
    assert data["actualSchemaVersion"] == "047"
    assert data["schemaCompatible"] is True
    import os

    assert data["buildCommit"] == (os.getenv("GIT_COMMIT", "").strip() or "unknown")


def test_health_version_never_fabricates_actual_version(monkeypatch):
    """无台账/台账不可读 → actualSchemaVersion 显式 unverified，不得报出编造版本号。"""
    import modules.security.schema_gate as sg

    monkeypatch.setattr(sg, "read_actual_schema_version", lambda cur=None: None)
    monkeypatch.setattr(sg, "check_required_application_schema", lambda cur=None: {"ok": True})
    from fastapi.testclient import TestClient

    from app import app

    data = TestClient(app).get("/health/version").json()["data"]
    assert data["actualSchemaVersion"] == "unverified"
    assert data["requiredSchemaVersion"] == sg.REQUIRED_APPLICATION_SCHEMA_VERSION
    # 无台账但结构已实测兼容 → 可如实声明兼容
    assert data["schemaCompatible"] is True


def test_health_version_schema_incompatible_or_db_down(monkeypatch):
    """结构校验失败/数据库不可用 → schemaCompatible=False，不虚报兼容。"""
    import modules.security.schema_gate as sg

    monkeypatch.setattr(sg, "read_actual_schema_version", lambda cur=None: None)
    monkeypatch.setattr(sg, "check_required_application_schema", lambda cur=None: {"ok": False})
    from fastapi.testclient import TestClient

    from app import app

    data = TestClient(app).get("/health/version").json()["data"]
    assert data["schemaCompatible"] is False

    def _boom(cur=None):
        raise RuntimeError("db down")

    monkeypatch.setattr(sg, "check_required_application_schema", _boom)
    data = TestClient(app).get("/health/version").json()["data"]
    assert data["schemaCompatible"] is False
    assert data["actualSchemaVersion"] == "unverified"
