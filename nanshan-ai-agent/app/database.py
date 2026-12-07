from contextlib import contextmanager
from threading import BoundedSemaphore, Lock

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import PoolError, ThreadedConnectionPool

from app.config import settings

# 进程级连接池：限制最大连接数，避免与主服务争抢 PG max_connections
_pool = None
_pool_lock = Lock()
_connection_slots = BoundedSemaphore(settings.DB_MAX_CONN)


class DatabaseBusyError(RuntimeError):
    pass


def _get_pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = ThreadedConnectionPool(
                    minconn=1,
                    maxconn=settings.DB_MAX_CONN,
                    host=settings.DB_HOST,
                    port=settings.DB_PORT,
                    dbname=settings.DB_NAME,
                    user=settings.DB_USER,
                    password=settings.DB_PASSWORD,
                    connect_timeout=5,
                    options=f"-c statement_timeout={settings.DB_STATEMENT_TIMEOUT_MS}",
                    cursor_factory=RealDictCursor,
                    # E4: TCP keepalive，与主服务 db.py 保持一致
                    keepalives=1,
                    keepalives_idle=30,
                    keepalives_interval=10,
                    keepalives_count=3,
                )
    return _pool


@contextmanager
def get_db():
    conn = None
    discard = False
    if not _connection_slots.acquire(timeout=settings.DB_POOL_WAIT_SECONDS):
        raise DatabaseBusyError("AI 数据库连接繁忙，请稍后重试")

    try:
        pool = _get_pool()
        try:
            conn = pool.getconn()
        except PoolError as exc:
            raise DatabaseBusyError("AI 数据库连接繁忙，请稍后重试") from exc
        if conn.closed:
            pool.putconn(conn, close=True)
            conn = pool.getconn()

        # 当前 AI 服务只允许读数据库
        conn.set_session(
            readonly=True,
            autocommit=True,
        )

        yield conn
    except BaseException:
        discard = True
        raise

    finally:
        if conn is not None:
            try:
                _get_pool().putconn(conn, close=discard or bool(conn.closed))
            finally:
                _connection_slots.release()
        else:
            _connection_slots.release()


def verify_ai_db_role_privileges(conn=None, *, enforce: bool | None = None) -> dict:
    """校验当前实际登录数据库账号的有效角色权限（不信任环境变量名），确保最小权限边界。"""
    should_enforce = settings.AI_ENFORCE_LEAST_PRIVILEGE if enforce is None else bool(enforce)

    def _inspect(connection) -> dict:
        violations: list[str] = []
        with connection.cursor() as cur:
            cur.execute(
                "SELECT current_user AS user_name, COALESCE((SELECT rolsuper FROM pg_roles WHERE rolname = current_user), FALSE) AS is_super"
            )
            row = cur.fetchone() or {}
            current_user = row["user_name"] if isinstance(row, dict) else row[0]
            is_super = bool(row["is_super"] if isinstance(row, dict) else row[1])
            if is_super:
                violations.append("CURRENT_USER_IS_SUPERUSER")

            for sensitive_tbl in ("app_user", "user_credential", "auth_session"):
                cur.execute("SELECT to_regclass(%s) AS rel", (sensitive_tbl,))
                rel_row = cur.fetchone()
                exists = bool(rel_row["rel"] if isinstance(rel_row, dict) else (rel_row[0] if rel_row else False))
                if exists:
                    cur.execute("SELECT has_table_privilege(current_user, %s, 'SELECT') AS allowed", (sensitive_tbl,))
                    priv_row = cur.fetchone()
                    if bool(priv_row["allowed"] if isinstance(priv_row, dict) else priv_row[0]):
                        violations.append(f"FORBIDDEN_SELECT:{sensitive_tbl}")

            for ro_tbl in ("achievement", "demand"):
                cur.execute("SELECT to_regclass(%s) AS rel", (ro_tbl,))
                rel_row = cur.fetchone()
                exists = bool(rel_row["rel"] if isinstance(rel_row, dict) else (rel_row[0] if rel_row else False))
                if exists:
                    cur.execute("SELECT has_table_privilege(current_user, %s, 'INSERT') AS allowed", (ro_tbl,))
                    priv_row = cur.fetchone()
                    if bool(priv_row["allowed"] if isinstance(priv_row, dict) else priv_row[0]):
                        violations.append(f"FORBIDDEN_INSERT:{ro_tbl}")

            for view_name in ("v_ai_public_achievement", "v_ai_public_demand", "v_ai_public_embedding", "v_ai_public_kg_edge"):
                cur.execute("SELECT to_regclass(%s) AS rel", (view_name,))
                rel_row = cur.fetchone()
                exists = bool(rel_row["rel"] if isinstance(rel_row, dict) else (rel_row[0] if rel_row else False))
                if exists:
                    cur.execute("SELECT has_table_privilege(current_user, %s, 'SELECT') AS allowed", (view_name,))
                    priv_row = cur.fetchone()
                    if not bool(priv_row["allowed"] if isinstance(priv_row, dict) else priv_row[0]):
                        violations.append(f"MISSING_SELECT:{view_name}")

        ok = len(violations) == 0
        if should_enforce and not ok:
            raise RuntimeError(f"AI 数据库最小权限校验失败 (user={current_user}): {violations}")
        return {"ok": ok, "currentUser": current_user, "isSuperuser": is_super, "violations": violations}

    if conn is not None:
        return _inspect(conn)
    with get_db() as db_conn:
        return _inspect(db_conn)