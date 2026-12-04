"""
数据库访问（PostgreSQL / psycopg2，T007：进程级连接池 + 显式事务边界）

架构：
- ThreadedConnectionPool：进程内共享池（DB_POOL_MIN/DB_POOL_MAX/DB_CONNECT_TIMEOUT 见 config）
- 生命周期：app.py lifespan 启动时 init_pool()、退出时 close_pool()
- 懒初始化兜底：未走 lifespan 的脚本/测试首次访问时自动建池
- 借出/归还同线程配对是项目约定（with 块保证）；psycopg2 2.9 池按唯一 key +
  id(conn) 记账，本身不要求同线程（实测语义见 docs/db-session.md）

事务边界：
- transaction()：多语句原子写（推荐写路径使用）
- get_cursor(commit=True)：单语句写，成功 commit / 异常 rollback（兼容存量调用点）
- get_cursor(commit=False)：只读；归还时 psycopg2 pool 对残留事务统一 rollback

异常安全：
- 池耗尽（PoolError）→ 等待归还（DB_POOL_ACQUIRE_TIMEOUT），超时仍耗尽则
  转为 OperationalError，统一映射 503（core/exception_handlers）
- putconn 按连接状态处理：UNKNOWN（服务端已断）→ 关闭；空闲池已满（≥ minconn）
  → 直接关闭（psycopg2 语义，池复用上限即 minconn）；否则按状态清理后回池

行为对齐说明（与原 thread-local 版一致）：
- RealDictCursor：fetchone/fetchall 返回 dict
- jsonb 列默认解析为 Python dict/list（服务层 _parse_json 同时兼容 str/obj）
- TIMESTAMPTZ 读取为带时区 datetime（会话时区 Asia/Shanghai）
"""

import contextvars
import logging
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager, suppress

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import PoolError, ThreadedConnectionPool

from config import settings

logger = logging.getLogger("nanshan.db")

_pool: ThreadedConnectionPool | None = None
_pool_lock = threading.Lock()
_acquire_cond = threading.Condition()

# 连接复用上限（秒）：超过则视为过期，归还前关闭重建，避免长期持有
# 已被对端/网络中断的连接。与 keepalives_idle=30 互补，提供应用层兜底。
_CONN_RECYCLE_SECONDS = 300
_DB_SLOW_QUERY_MS = 500.0  # 单游标作用域耗时超过此阈值计入 nanshan_db_slow_queries_total
# 借出连接时记录的创建/复用时间戳，用于过期判定。
_conn_born: dict[int, float] = {}


def _connect_kwargs() -> dict:
    return {
        "host": settings.DB_HOST,
        "port": settings.DB_PORT,
        "user": settings.DB_USER,
        "password": settings.DB_PASSWORD,
        "dbname": settings.DB_NAME,
        "cursor_factory": RealDictCursor,
        "connect_timeout": settings.DB_CONNECT_TIMEOUT,
        "application_name": settings.APP_NAME,
        # TCP keepalive：尽快感知被网络设备/数据库重启断开的死连接
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3,
    }


def init_pool() -> None:
    """创建进程级连接池（幂等，线程安全）。

    DB 暂不可用时以空池（minconn=0）启动，不阻塞服务启动：
    健康检查照常报 degraded，DB 恢复后 getconn 懒建连接自动恢复。
    """
    global _pool
    with _pool_lock:
        if _pool is not None:
            return
        kwargs = _connect_kwargs()
        try:
            _pool = ThreadedConnectionPool(settings.DB_POOL_MIN, settings.DB_POOL_MAX, **kwargs)
        except psycopg2.Error as e:
            logger.warning("连接池初始化失败，降级为空池懒填充：%s", e)
            _pool = ThreadedConnectionPool(0, settings.DB_POOL_MAX, **kwargs)
        logger.info(
            "DB 连接池就绪（min=%s max=%s db=%s@%s:%s）",
            settings.DB_POOL_MIN,
            settings.DB_POOL_MAX,
            settings.DB_NAME,
            settings.DB_HOST,
            settings.DB_PORT,
        )


def close_pool() -> None:
    """关闭连接池（幂等）。lifespan 退出时调用。"""
    global _pool
    with _pool_lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.closeall()
    with _acquire_cond:
        _acquire_cond.notify_all()


def _get_pool() -> ThreadedConnectionPool:
    if _pool is None:
        init_pool()
    return _pool  # type: ignore[return-value]


def _acquire_conn():
    """从池借出连接；池满时等待归还，超时仍耗尽则 OperationalError（→ 503）。"""
    timeout = max(0.0, float(settings.DB_POOL_ACQUIRE_TIMEOUT))
    deadline = time.monotonic() + timeout
    while True:
        try:
            return _get_pool().getconn()
        except PoolError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise psycopg2.OperationalError("connection pool exhausted") from None
            with _acquire_cond:
                # 归还可能发生在首次 getconn 失败与入等待之间；持锁再试一次避免丢失唤醒
                try:
                    return _get_pool().getconn()
                except PoolError:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise psycopg2.OperationalError("connection pool exhausted") from None
                    _acquire_cond.wait(timeout=remaining)


def _release_conn(conn) -> None:
    """归还连接。

    psycopg2 putconn 按连接状态处理：UNKNOWN（服务端已断）→ 关闭；
    事务残留 → rollback 后回池；IDLE → 直接回池复用。
    超过 _CONN_RECYCLE_SECONDS 的连接直接关闭，不再回池，避免下个请求
    拿到一条已被对端断开的死连接。
    """
    pool = _pool
    born = _conn_born.pop(id(conn), None)
    recycle = born is not None and (time.monotonic() - born) > _CONN_RECYCLE_SECONDS
    try:
        if pool is None:  # close_pool 之后的退出竞态：直接关闭
            conn.close()
        elif recycle:
            # 老连接：归还前关闭，不让池再借出死连接。
            with suppress(Exception):
                conn.close()
        else:
            pool.putconn(conn)
    except Exception:
        logger.warning("归还连接异常，强制关闭", exc_info=True)
        with suppress(Exception):
            conn.close()
    finally:
        with _acquire_cond:
            _acquire_cond.notify()


# E9: 异常后校验策略 — 仅在上次使用报错后探活，正常复用跳过 ping。
# dirty 标记记录连接是否经历过异常
_dirty_conns: set[int] = set()


@contextmanager
def get_conn():
    """借出一个池化连接，用毕归还（事务清理由 putconn 兜底）。

    E9: 异常后校验 — 仅标记为 dirty 的连接才做 SELECT 1 探活，
    正常复用跳过 ping，避免高并发下每请求多一次 DB 往返。
    """
    conn = _acquire_conn()
    conn_id = id(conn)
    try:
        if conn_id in _dirty_conns:
            _dirty_conns.discard(conn_id)
            if not _ping(conn):
                conn = _replace_conn(conn)
                conn_id = id(conn)
        _conn_born.setdefault(conn_id, time.monotonic())
        yield conn
    except Exception:
        _dirty_conns.add(conn_id)
        raise
    finally:
        _release_conn(conn)


def _ping(conn) -> bool:
    """轻量存活探测：SELECT 1。失败即视为坏连接。"""
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT 1")
            cur.fetchone()
        finally:
            cur.close()
        # 探测本身会开启事务，回滚以免影响后续业务事务边界。
        with suppress(Exception):
            conn.rollback()
        return True
    except Exception:
        return False


def _replace_conn(conn) -> "psycopg2.extensions.connection":
    """关闭坏连接并向池借一条新连接；池空时返回一条新建连接。"""
    with suppress(Exception):
        conn.close()
    _conn_born.pop(id(conn), None)
    try:
        return _acquire_conn()
    except Exception:
        # 池不可用兜底：直接建一条裸连接，归还逻辑会再处理。
        return psycopg2.connect(**_connect_kwargs())


@contextmanager
def get_cursor(commit: bool = False):
    """单语句游标（兼容层）：commit=True 时成功后提交，异常一律回滚。"""
    with get_conn() as conn:
        cur = conn.cursor()
        _started = time.monotonic()
        try:
            yield cur
            if commit:
                conn.commit()
            else:
                # psycopg2 即使执行 SELECT 也会开启事务；线程长连接若不结束事务，
                # 会长期持有 AccessShareLock，阻塞后续 ALTER TABLE 等迁移。
                conn.rollback()
        except Exception:
            # 坏连接由归还逻辑关闭，不掩盖业务异常
            with suppress(Exception):
                conn.rollback()
            raise
        finally:
            cur.close()
            if (time.monotonic() - _started) * 1000.0 > _DB_SLOW_QUERY_MS:
                from core.observability import metrics

                metrics.record_db_slow_query()


@contextmanager
def transaction():
    """多语句原子事务：块内全部成功才 commit，任一异常整体 rollback。"""
    with get_conn() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            with suppress(Exception):
                conn.rollback()
            raise


_concurrency_observer: contextvars.ContextVar[Callable[[str, BaseException], None] | None] = contextvars.ContextVar(
    "_concurrency_observer", default=None
)


def set_concurrency_retry_observer(observer: Callable[[str, BaseException], None] | None) -> contextvars.Token:
    """Register a per-context observer notified on real 40P01/40001 concurrency errors before retry."""
    return _concurrency_observer.set(observer)


def reset_concurrency_retry_observer(token: contextvars.Token) -> None:
    _concurrency_observer.reset(token)


def is_retryable_db_concurrency_error(exc: BaseException) -> str | None:
    """Return 'deadlock' (40P01) or 'serialization' (40001) if retryable, else None."""
    pgcode = getattr(exc, "pgcode", None)
    if pgcode == "40P01":
        return "deadlock"
    if pgcode == "40001":
        return "serialization"
    err_mod = getattr(psycopg2, "errors", None)
    if err_mod is not None:
        dl = getattr(err_mod, "DeadlockDetected", None)
        if dl is not None and isinstance(exc, dl):
            return "deadlock"
        sf = getattr(err_mod, "SerializationFailure", None)
        if sf is not None and isinstance(exc, sf):
            return "serialization"
    return None


def run_with_deadlock_retry[T](fn: Callable[[], T], *, max_attempts: int = 3) -> T:
    """对纯数据库安全事务在发生 40P01/40001 时执行有界重试，并如实通知并发观测器。"""
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            return fn()
        except psycopg2.Error as exc:
            kind = is_retryable_db_concurrency_error(exc)
            if kind is not None:
                obs = _concurrency_observer.get()
                if obs is not None:
                    with suppress(Exception):
                        obs(kind, exc)
            if kind is None or attempt + 1 >= attempts:
                raise
            time.sleep(0.01 * (attempt + 1))
    raise RuntimeError("unreachable")
