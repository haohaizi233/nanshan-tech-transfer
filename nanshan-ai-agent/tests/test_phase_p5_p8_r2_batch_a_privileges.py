"""Phase P5-P8-R2 Batch A: AI 数据库最小权限、安全视图与结构化异常分类测试。"""

from __future__ import annotations

import os
import uuid

import psycopg2
import pytest

from app.database import verify_ai_db_role_privileges
from app.services.graph_retrieval import query_graph_augmented_recall
from app.services.pgvector_retrieval import pgvector_available, query_pgvector_nearest
from app.services.retrieval_diagnostics import (
    RetrievalErrorCode,
    RetrievalPermissionError,
    classify_db_error,
)


def _pg_dsn() -> str | None:
    return os.getenv("TEST_PG_DSN") or os.getenv("SMS_TEST_POSTGRES_DSN") or os.getenv("DATABASE_URL")


class _FakePgError(Exception):
    def __init__(self, msg: str, pgcode: str):
        super().__init__(msg)
        self.pgcode = pgcode


def test_a02_classify_db_error_distinguishes_permission_timeout_and_dimension():
    assert classify_db_error(_FakePgError("permission denied for table ai_embedding_record", "42501")) == RetrievalErrorCode.PERMISSION_DENIED
    assert classify_db_error(_FakePgError("canceling statement due to statement timeout", "57014")) == RetrievalErrorCode.QUERY_TIMEOUT
    assert classify_db_error(_FakePgError("different vector dimensions 64 and 128", "XX000")) == RetrievalErrorCode.VECTOR_DIMENSION_MISMATCH
    assert classify_db_error(RuntimeError("connection refused")) == RetrievalErrorCode.CHANNEL_UNAVAILABLE


def test_a02_pgvector_and_graph_never_silence_permission_denied():
    class _PermDeniedCur:
        def execute(self, sql, params=()):
            raise _FakePgError("permission denied for relation ai_embedding_record", "42501")

        def fetchone(self):
            return None

        def fetchall(self):
            return []

    cur = _PermDeniedCur()
    with pytest.raises(RetrievalPermissionError) as exc1:
        pgvector_available(cur)
    assert exc1.value.error_code == RetrievalErrorCode.PERMISSION_DENIED

    with pytest.raises(RetrievalPermissionError) as exc2:
        query_pgvector_nearest(cur, entity_type="achievement", query_vector=[0.1, 0.2])
    assert exc2.value.error_code == RetrievalErrorCode.PERMISSION_DENIED

    with pytest.raises(RetrievalPermissionError) as exc3:
        query_graph_augmented_recall(cur, entity_type="achievement", seed_ids=[1, 2])
    assert exc3.value.error_code == RetrievalErrorCode.PERMISSION_DENIED


def test_a01_verify_ai_db_role_privileges_rejects_superuser_or_excessive_grants():
    class _MockSuperCur:
        def __init__(self):
            self._last_sql = ""

        def execute(self, sql, params=()):
            self._last_sql = sql

        def fetchone(self):
            if "has_table_privilege" in self._last_sql:
                return {"allowed": True}
            if "to_regclass" in self._last_sql:
                return {"rel": "app_user"}
            if "current_user AS user_name" in self._last_sql:
                return {"user_name": "postgres", "is_super": True}
            return None

    class _MockConn:
        def cursor(self):
            class _CM:
                def __enter__(self_inner):
                    return _MockSuperCur()

                def __exit__(self_inner, *args):
                    return False

            return _CM()

    res = verify_ai_db_role_privileges(conn=_MockConn(), enforce=False)
    assert res["ok"] is False
    assert "CURRENT_USER_IS_SUPERUSER" in res["violations"]
    assert "FORBIDDEN_SELECT:app_user" in res["violations"]

    with pytest.raises(RuntimeError):
        verify_ai_db_role_privileges(conn=_MockConn(), enforce=True)


def test_a03_real_isolated_login_ai_role_end_to_end():
    dsn = _pg_dsn()
    if not dsn:
        pytest.skip("未配置 TEST_PG_DSN / SMS_TEST_POSTGRES_DSN，跳过真实 PostgreSQL LOGIN 隔离角色验收")

    role_name = f"ai_login_test_{uuid.uuid4().hex[:8]}"
    role_pw = f"AiTest_{uuid.uuid4().hex[:12]}!"
    admin_conn = psycopg2.connect(dsn)
    admin_conn.autocommit = True
    try:
        with admin_conn.cursor() as cur:
            cur.execute(f"CREATE ROLE {role_name} LOGIN PASSWORD %s INHERIT", (role_pw,))
            cur.execute(f"GRANT ai_reader_role TO {role_name}")

        info = admin_conn.get_dsn_parameters()
        ai_conn = psycopg2.connect(
            host=info.get("host", "127.0.0.1"),
            port=int(info.get("port", 5432)),
            dbname=info.get("dbname", "postgres"),
            user=role_name,
            password=role_pw,
        )
        try:
            ai_conn.set_session(readonly=True, autocommit=True)
            report = verify_ai_db_role_privileges(conn=ai_conn, enforce=True)
            assert report["ok"] is True
            assert report["isSuperuser"] is False

            with ai_conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM v_ai_public_achievement")
                assert cur.fetchone()[0] >= 0
                cur.execute("SELECT COUNT(*) FROM v_ai_public_kg_edge")
                assert cur.fetchone()[0] >= 0
                with pytest.raises(psycopg2.Error):
                    cur.execute("SELECT COUNT(*) FROM app_user")
                with pytest.raises(psycopg2.Error):
                    cur.execute("SELECT COUNT(*) FROM auth_session")
        finally:
            ai_conn.close()
    finally:
        with admin_conn.cursor() as cur:
            cur.execute(f"REVOKE ai_reader_role FROM {role_name}")
            cur.execute(f"DROP ROLE IF EXISTS {role_name}")
        admin_conn.close()
