"""Phase P3-R / R9：业务事件真实采集与事务安全（CR-09 / CR-10）。

真实 PostgreSQL（临时库全量迁移重放），禁止用 MagicMock 伪造核心门禁：
- R9.1 埋点存在性：10 个事件在真实业务路径有 record_product_event 调用（源码 AST 断言）；
- R9.2 元数据白名单：任意键（description/note/value/自由文本）不得进入事件元数据；
- R9.3 Savepoint 事务隔离：统计事件 INSERT 失败不使业务事务 aborted；
- R9.4 指标口径：clicksPerRequest / requestClickRate / impressionClickRate 语义正确。
"""

from __future__ import annotations

import ast
import sys
import uuid
from pathlib import Path

import pytest
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_migrations_fresh_replay import fresh_db, migrated_db  # noqa: E402,F401

# 实库测试通过 migrated_db / fresh_db fixture 自动 skip（未配置 SMS_TEST_POSTGRES=1 时）；
# AST 埋点测试不依赖 DB，始终运行。


def _factory(conn):
    def f(commit=False):
        cur = conn.cursor(cursor_factory=RealDictCursor)
        return _Ctx(cur, conn, commit)

    return f


class _Ctx:
    def __init__(self, cur, conn, commit):
        self.cur, self.conn, self.commit = cur, conn, commit

    def __enter__(self):
        return self.cur

    def __exit__(self, *exc):
        if exc[0] is None and self.commit:
            self.conn.commit()
        else:
            self.conn.rollback()
        self.cur.close()
        return False


def _wire(monkeypatch, conn):
    from modules.analytics import service as analytics

    monkeypatch.setattr(analytics, "get_cursor", _factory(conn))


def _new_user(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO app_user(user_no) VALUES (%s) RETURNING id", (f"r9-{uuid.uuid4().hex[:10]}",))
        uid = cur.fetchone()[0]
    conn.commit()
    return uid


# ── R9.1 埋点存在性（AST 静态断言：真实业务文件必须调用 record_product_event） ──

_EXPECTED_CALL_SITES = {
    "achievement_viewed": ("modules/achievement/service.py", "get_achievement_detail"),
    "demand_viewed": ("modules/demand/service.py", "get_demand_detail"),
    "search_executed": ("routes/search.py", "search_endpoint"),
    "ai_match_requested": ("routes/ai.py", "ai_match"),
    "ai_result_clicked": ("routes/ai.py", "ai_card_clicked"),
    "cooperation_requested": ("modules/cooperation/service.py", "create_intent"),
    "cooperation_accepted": ("modules/cooperation/service.py", "_transition"),
    "cooperation_confirmed": ("modules/cooperation/service.py", "_transition"),
    "cooperation_completed": ("modules/cooperation/service.py", "_transition"),
    "organization_joined": ("modules/membership/service.py", "apply_membership"),
}


def _calls_in(path: Path, func_name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    events: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id == "record_product_event"
                ):
                    if sub.args and isinstance(sub.args[0], ast.Constant):
                        events.add(str(sub.args[0].value))
    return events


@pytest.mark.parametrize("event,target", _EXPECTED_CALL_SITES.items())
def test_real_business_path_has_event_emission(event, target):
    """R9.1：每个事件必须在真实业务函数中有 record_product_event 调用。"""
    rel, func = target
    events = _calls_in(ROOT / rel, func)
    assert event in events, f"{rel}:{func} 缺少 {event} 埋点，实际={events}"


# ── R9.2 元数据白名单（真实 PG 写入后回读 JSONB） ──


def test_metadata_allowlist_drops_free_text(migrated_db, monkeypatch):
    _wire(monkeypatch, migrated_db)
    from modules.analytics.service import record_product_event

    assert (
        record_product_event(
            "search_executed",
            actor_user_id=1,
            metadata={
                "source": "h5",
                "searchType": "all",
                "resultCount": 7,
                "q": "用户原始搜索词",
                "description": "任意文本",
                "note": "备注",
                "value": "自由值",
                "phone": "13812341234",
                "prompt": "完整对话",
            },
        )
        is True
    )
    migrated_db.commit()
    with migrated_db.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT metadata FROM product_event WHERE event_name='search_executed' ORDER BY id DESC LIMIT 1")
        meta = dict(cur.fetchone()["metadata"])
    assert meta == {"source": "h5", "searchType": "all", "resultCount": 7}, meta
    for forbidden in ("q", "description", "note", "value", "phone", "prompt"):
        assert forbidden not in meta


def test_unknown_event_and_legacy_path_unchanged(migrated_db, monkeypatch):
    _wire(monkeypatch, migrated_db)
    from modules.analytics.service import record_product_event

    assert record_product_event("unknown_event") is False
    assert record_product_event("achievement_viewed", actor_user_id=1, metadata={"source": "wx"}) is True
    migrated_db.commit()
    with migrated_db.cursor() as cur:
        cur.execute("SELECT count(*) FROM product_event WHERE event_name='unknown_event'")
        assert cur.fetchone()[0] == 0


# ── R9.3 Savepoint 事务隔离（真实 PG：INSERT 失败后业务事务仍可用） ──


def test_event_insert_failure_does_not_abort_business_transaction(migrated_db, monkeypatch):
    _wire(monkeypatch, migrated_db)
    from modules.analytics.service import record_product_event

    # 人为制造事件表不可用（重命名），模拟统计事件写入失败
    with migrated_db.cursor() as cur:
        cur.execute("ALTER TABLE product_event RENAME TO product_event_bak")
    migrated_db.commit()
    try:
        with migrated_db.cursor() as cur:
            cur.execute(
                "INSERT INTO app_user(user_no) VALUES (%s) RETURNING id", (f"r9-savepoint-{uuid.uuid4().hex[:8]}",)
            )
            uid = cur.fetchone()[0]
            # 统计事件写失败应返回 False，不抛异常、不污染业务事务
            ok = record_product_event("achievement_viewed", actor_user_id=uid, cur=cur)
            assert ok is False
            # 关键断言：业务事务未 aborted，后续语句仍可执行
            cur.execute("SELECT id FROM app_user WHERE id=%s", (uid,))
            assert cur.fetchone()[0] == uid
        migrated_db.commit()
    finally:
        with migrated_db.cursor() as cur:
            cur.execute("ALTER TABLE product_event_bak RENAME TO product_event")
        migrated_db.commit()


# ── R9.4 指标口径（真实 PG：去重归因 + 无曝光事件不虚构 CTR） ──


def test_metric_definitions_and_attribution(migrated_db, monkeypatch):
    _wire(monkeypatch, migrated_db)
    from modules.analytics.service import get_operational_metrics, record_product_event

    uid = _new_user(migrated_db)
    # 3 个请求，其中 2 个有点击；另加重复点击验证请求级去重
    for i, turn in enumerate(("turn-a", "turn-b", "turn-c")):
        assert record_product_event("ai_match_requested", actor_user_id=uid, metadata={"turnId": turn})
    assert record_product_event("ai_result_clicked", actor_user_id=uid, metadata={"turnId": "turn-a", "position": 1})
    assert record_product_event("ai_result_clicked", actor_user_id=uid, metadata={"turnId": "turn-a", "position": 2})
    assert record_product_event("ai_result_clicked", actor_user_id=uid, metadata={"turnId": "turn-b", "position": 1})
    migrated_db.commit()

    metrics = get_operational_metrics(days=1)
    assert metrics["eventCounts"]["ai_match_requested"] == 3
    assert metrics["eventCounts"]["ai_result_clicked"] == 3
    assert metrics["clicksPerRequest"] == 1.0  # 3 点击 / 3 请求
    assert metrics["requestClickRate"] == pytest.approx(2 / 3, abs=0.0001)  # 2/3 请求有点击，重复点击去重
    assert metrics["impressionClickRate"] is None  # 无曝光事件，禁止虚构
    assert metrics["attribution"]["impressionEventTracked"] is False
    assert metrics["attribution"]["requestsWithClick"] == 2
    assert metrics["attribution"]["attributedRequests"] == 3
    assert "非去重" in metrics["definitions"]["clicksPerRequest"]
    assert "非严格 CTR" in metrics["definitions"]["aiCtr"]
