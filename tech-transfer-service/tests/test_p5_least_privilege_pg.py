"""Phase P5-P8-R1 Batch E: 真实 PostgreSQL AI 只读角色最小权限验证（E02）。"""

from __future__ import annotations

import psycopg2
import pytest

from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db


def _as_ai_reader(conn):
    cur = conn.cursor()
    cur.execute("SET ROLE ai_reader_role")
    return cur


def test_ai_reader_role_can_read_business_tables(migrated_db):
    conn = migrated_db
    cur = _as_ai_reader(conn)
    for table in ("achievement", "demand", "institution"):
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        assert cur.fetchone()[0] >= 0
    cur.execute("RESET ROLE")
    conn.rollback()


@pytest.mark.parametrize(
    "table",
    ["user_credential", "auth_session", "auth_challenge", "app_user", "audit_log"],
)
def test_ai_reader_role_cannot_read_sensitive_tables(migrated_db, table):
    conn = migrated_db
    cur = _as_ai_reader(conn)
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        cur.execute(f"SELECT 1 FROM {table} LIMIT 1")
    conn.rollback()


def test_ai_reader_role_cannot_write_or_ddl(migrated_db):
    conn = migrated_db
    cur = _as_ai_reader(conn)
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        cur.execute("UPDATE achievement SET title = title WHERE FALSE")
    conn.rollback()

    cur = _as_ai_reader(conn)
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        cur.execute("DELETE FROM demand WHERE FALSE")
    conn.rollback()

    cur = _as_ai_reader(conn)
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        cur.execute("CREATE TABLE ai_reader_should_not_create (id INT)")
    conn.rollback()
