"""Phase R7.3：AI Chat 专项健康诊断与分层就绪（测试先行）。

覆盖任务书 R7.3 验收点：
- 16 项诊断清单全部真实可显示；Worker 状态证据化（无证据 → "unknown"，禁止伪造健康）；
- 五级就绪区分（整体存活 / 普通业务 / AI 对话 / AI 评价 / 安全投递），
  非核心依赖（Agent/Redis/评测 Worker）故障只降级对应层级，不得拖垮普通业务；
- 详细诊断鉴权收紧：APP_ENV=local 不再无条件公开（FRP 公网暴露场景回归用例）。
"""

from __future__ import annotations

import os
import sys
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PG_DSN = os.getenv("SMS_TEST_POSTGRES_DSN") or (
    "postgresql://postgres:postgres123@127.0.0.1:5432/postgres" if os.getenv("SMS_TEST_POSTGRES") == "1" else None
)

# 复用迁移链全新库 fixture（含全部真实表结构）
from tests.test_migrations_fresh_replay import fresh_db, migrated_db  # noqa: E402,F401

CHECKLIST_KEYS = {
    "apiAlive",
    "databaseReady",
    "schemaCompatible",
    "redisReady",
    "agentReachable",
    "agentModelConfigured",
    "agentProtocolCompatible",
    "chatWorkerAlive",
    "chatWorkerHeartbeatFresh",
    "chatWorkerCapacity",
    "evaluationWorkerAlive",
    "executionSlotsAvailable",
    "oldestQueuedTaskAgeSeconds",
    "oldestRunningTaskAgeSeconds",
    "securityDeliveryConsumerAlive",
    "securityMaintenanceLastSuccess",
}

READINESS_KEYS = {"serviceAlive", "businessReady", "aiChatReady", "aiEvalReady", "securityDeliveryReady"}


def _factory(conn):
    @contextmanager
    def f():
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cur
        finally:
            cur.close()

    return f


def _iso(seconds_ago: float = 0.0) -> str:
    return (datetime.now(UTC) - timedelta(seconds=seconds_ago)).isoformat()


def _healthy_probes() -> dict:
    return {
        "agent_probe": lambda: {
            "reachable": True,
            "modelConfigured": True,
            "protocolCompatible": True,
            "error": None,
        },
        "redis_probe": lambda: True,
        "provider_configured": lambda: True,
        "delivery_status_fn": lambda: {
            "running": True,
            "lastRunAt": _iso(5),
            "lastSuccessAt": _iso(5),
            "lastError": None,
        },
        "maintenance_status_fn": lambda: {
            "running": True,
            "lastSuccessAt": _iso(5),
            "lastError": None,
            "pendingRiskSyncCount": 0,
        },
    }


def _seed_chat_worker(conn, *, worker_id="diag-w1", heartbeat_ago=0.0, capacity=4):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_chat_worker(worker_id, heartbeat_at, agent_reachable, capacity)
                       VALUES (%s, clock_timestamp() - %s * interval '1 second', true, %s)""",
            (worker_id, heartbeat_ago, capacity),
        )
    conn.commit()


def _seed_ai_task(conn, user_id, *, status, created_ago=0.0, updated_ago=0.0, started_ago=None):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_task(task_type, status, created_by_user_id, input_snapshot, input_data_version,
                       created_at, updated_at, started_at)
                       VALUES ('evaluation', %s, %s, '{}'::jsonb, 'v1',
                       clock_timestamp() - %s * interval '1 second',
                       clock_timestamp() - %s * interval '1 second',
                       CASE WHEN %s::double precision IS NULL THEN NULL
                            ELSE clock_timestamp() - %s * interval '1 second' END)""",
            (status, user_id, created_ago, updated_ago, started_ago, started_ago),
        )
    conn.commit()


def _new_user(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO app_user(user_no) VALUES (%s) RETURNING id", (f"diag-{uuid.uuid4().hex[:10]}",))
        uid = cur.fetchone()[0]
    conn.commit()
    return uid


def test_managed_evaluation_requires_worker_on_active_version(migrated_db, monkeypatch):
    from config import settings
    from modules.ops.health_diagnostics import collect_ai_chat_health

    monkeypatch.setattr(settings, "AI_RUNTIME_ENABLED", True)
    _seed_ai_task(migrated_db, _new_user(migrated_db), status="succeeded")
    instance = str(uuid.uuid4())
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_runtime_version(schema_version, content, content_hash)
               VALUES (1, '{}'::jsonb, repeat('0', 64)) RETURNING id"""
        )
        version = cur.fetchone()[0]
        cur.execute("UPDATE ai_runtime_configuration SET active_version = %s WHERE singleton", (version,))
        cur.execute(
            "INSERT INTO ai_runtime_instance(id, role, pid) VALUES (%s, 'eval-worker', 99)",
            (instance,),
        )

    def ready():
        return collect_ai_chat_health(cursor_factory=_factory(migrated_db), **_healthy_probes())["readiness"][
            "aiEvalReady"
        ]

    assert not ready()
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("UPDATE ai_runtime_instance SET applied_version = %s WHERE id = %s", (version, instance))
    assert ready()
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            "UPDATE ai_runtime_instance SET heartbeat_at = now() - interval '11 seconds' WHERE id = %s", (instance,)
        )
    assert not ready()


def test_evaluation_worker_does_not_claim_or_reap_match_jobs(migrated_db, monkeypatch):
    from types import SimpleNamespace

    from modules.ai import worker

    user_id = _new_user(migrated_db)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_task(task_type, status, created_by_user_id, input_snapshot, input_data_version, started_at)
               VALUES ('match', 'queued', %s, '{}'::jsonb, 'v1', NULL),
                      ('match', 'running', %s, '{}'::jsonb, 'v1', now() - interval '1 day')""",
            (user_id, user_id),
        )
    _seed_ai_task(migrated_db, user_id, status="queued")
    monkeypatch.setattr(worker, "get_cursor", lambda commit=False: _factory(migrated_db)())
    monkeypatch.setattr(worker, "_running_count", 0)

    @contextmanager
    def transaction():
        with migrated_db:
            yield SimpleNamespace(cursor=lambda: migrated_db.cursor(cursor_factory=RealDictCursor))

    monkeypatch.setattr(worker, "transaction", transaction)
    assert worker.reap_stuck() == 0
    assert worker.claim_one()["task_type"] == "evaluation"
    assert worker.claim_one() is None
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT status FROM ai_task WHERE task_type = 'match' ORDER BY id")
        assert cur.fetchall() == [("queued",), ("running",)]


# ---------------------------------------------------------------------------
# 16 项诊断清单 + 五级就绪
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not PG_DSN, reason="需要 SMS_TEST_POSTGRES=1 实库环境")
def test_diagnostics_checklist_and_readiness_all_green(migrated_db):
    """16 项清单齐全且在健康种子数据下如实反映：Worker/槽位/任务龄/五级就绪。"""
    from modules.ops.health_diagnostics import collect_ai_chat_health

    user_id = _new_user(migrated_db)
    _seed_chat_worker(migrated_db)
    with migrated_db.cursor() as cur:
        # 槽位 1 占用（未过期）；槽位 2 租约过期（应回收为可用）；3/4 空闲
        cur.execute(
            "UPDATE ai_chat_execution_slot SET execution_id='e1', lease_until = clock_timestamp() + interval '30 seconds' WHERE slot_id = 1"
        )
        cur.execute(
            "UPDATE ai_chat_execution_slot SET execution_id='e2', lease_until = clock_timestamp() - interval '1 minute' WHERE slot_id = 2"
        )
    migrated_db.commit()
    _seed_ai_task(migrated_db, user_id, status="running", created_ago=40, updated_ago=10, started_ago=10)
    _seed_ai_task(migrated_db, user_id, status="queued", created_ago=30, updated_ago=30)

    out = collect_ai_chat_health(cursor_factory=_factory(migrated_db), **_healthy_probes())
    assert CHECKLIST_KEYS <= set(out), f"缺清单项: {CHECKLIST_KEYS - set(out)}"
    assert out["apiAlive"] is True
    assert out["databaseReady"] is True
    assert out["schemaCompatible"] is True
    assert out["redisReady"] is True
    assert out["agentReachable"] is True
    assert out["agentModelConfigured"] is True
    assert out["agentProtocolCompatible"] is True
    assert out["chatWorkerAlive"] is True
    assert out["chatWorkerHeartbeatFresh"] is True
    assert out["chatWorkerCapacity"] == 4
    assert out["evaluationWorkerAlive"] == "alive"  # 10 秒前仍有任务时间线活动
    assert out["executionSlotsAvailable"] == 3  # 2(过期回收)+3+4
    assert 25 <= out["oldestQueuedTaskAgeSeconds"] <= 60
    assert 5 <= out["oldestRunningTaskAgeSeconds"] <= 30
    assert out["securityDeliveryConsumerAlive"] is True
    assert out["securityMaintenanceLastSuccess"] is not None

    assert READINESS_KEYS <= set(out["readiness"])
    assert out["readiness"] == {
        "serviceAlive": True,
        "businessReady": True,
        "aiChatReady": True,
        "aiEvalReady": True,
        "securityDeliveryReady": True,
    }


@pytest.mark.skipif(not PG_DSN, reason="需要 SMS_TEST_POSTGRES=1 实库环境")
def test_chat_worker_stale_heartbeat_reports_not_alive(migrated_db):
    """心跳过期的 Chat Worker 必须如实报告 not alive（禁令 #10：禁止伪造 Worker 健康）。"""
    from modules.ops.health_diagnostics import collect_ai_chat_health

    _seed_chat_worker(migrated_db, heartbeat_ago=3600)
    out = collect_ai_chat_health(cursor_factory=_factory(migrated_db), **_healthy_probes())
    assert out["chatWorkerAlive"] is False
    assert out["chatWorkerHeartbeatFresh"] is False
    assert out["chatWorkerCapacity"] == 0
    assert out["readiness"]["aiChatReady"] is False
    assert out["readiness"]["businessReady"] is True  # 非核心依赖故障不得拖垮普通业务


@pytest.mark.skipif(not PG_DSN, reason="需要 SMS_TEST_POSTGRES=1 实库环境")
def test_evaluation_worker_evidence_based_states(migrated_db):
    """评测 Worker 无心跳机制——状态必须基于任务时间线证据：无证据 unknown，积压不消费 stale。"""
    from modules.ops.health_diagnostics import collect_ai_chat_health

    user_id = _new_user(migrated_db)

    # 情形 1：从未有任务 → 无证据，禁止伪造 alive
    out = collect_ai_chat_health(cursor_factory=_factory(migrated_db), **_healthy_probes())
    assert out["evaluationWorkerAlive"] == "unknown"

    # 情形 2：积压 10 分钟且无任何近期活动 → Worker 未消费（stale）
    _seed_ai_task(migrated_db, user_id, status="queued", created_ago=600, updated_ago=600)
    out = collect_ai_chat_health(cursor_factory=_factory(migrated_db), **_healthy_probes())
    assert out["evaluationWorkerAlive"] == "stale"
    assert out["readiness"]["aiEvalReady"] is False
    assert out["readiness"]["businessReady"] is True

    # 情形 3：30 秒前有完成任务（时间线活动）→ alive
    with migrated_db.cursor() as cur:
        cur.execute("UPDATE ai_task SET status='succeeded', updated_at = clock_timestamp() - interval '30 seconds'")
    migrated_db.commit()
    out = collect_ai_chat_health(cursor_factory=_factory(migrated_db), **_healthy_probes())
    assert out["evaluationWorkerAlive"] == "alive"
    assert out["readiness"]["aiEvalReady"] is True


@pytest.mark.skipif(not PG_DSN, reason="需要 SMS_TEST_POSTGRES=1 实库环境")
def test_readiness_tiers_isolate_non_core_failures(migrated_db):
    """Agent 不可达 / Provider 未配置只降级对应层级——非核心依赖故障不得停用不相关业务。"""
    from modules.ops.health_diagnostics import collect_ai_chat_health

    _seed_chat_worker(migrated_db)
    probes = _healthy_probes()
    probes["agent_probe"] = lambda: {
        "reachable": False,
        "modelConfigured": None,
        "protocolCompatible": None,
        "error": "connection_refused",
    }
    probes["provider_configured"] = lambda: False
    out = collect_ai_chat_health(cursor_factory=_factory(migrated_db), **probes)
    assert out["agentReachable"] is False
    assert out["readiness"]["aiChatReady"] is False
    assert out["readiness"]["aiEvalReady"] is False
    assert out["readiness"]["businessReady"] is True
    assert out["readiness"]["securityDeliveryReady"] is True
    assert out["readiness"]["serviceAlive"] is True


# ---------------------------------------------------------------------------
# 详细诊断鉴权收紧（FRP 公网暴露场景回归）
# ---------------------------------------------------------------------------


class _StubRequest:
    def __init__(self, headers: dict | None = None, host: str = "127.0.0.1"):
        self.headers = headers or {}
        self.client = type("_C", (), {"host": host})()


def test_internal_diag_auth_local_direct_only(monkeypatch):
    """APP_ENV=local 不再无条件公开：仅本机直连（私网来源 + 无代理转发头）可免密访问。"""
    from app import _internal_diagnostics_authorized
    from config import settings

    monkeypatch.delenv("INTERNAL_HEALTH_KEY", raising=False)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "APP_ENV", "local")
        # 本机直连 → 允许
        assert _internal_diagnostics_authorized(_StubRequest()) is True
        # 经 FRP/反向代理转发（带 X-Forwarded-For）→ 拒绝（复现旧行为的无条件公开缺陷）
        assert _internal_diagnostics_authorized(_StubRequest({"X-Forwarded-For": "203.0.113.7"})) is False
        assert _internal_diagnostics_authorized(_StubRequest({"X-Real-IP": "203.0.113.7"})) is False
        assert _internal_diagnostics_authorized(_StubRequest({"Forwarded": "for=203.0.113.7"})) is False
        # 非私网来源 → 拒绝
        assert _internal_diagnostics_authorized(_StubRequest(host="203.0.113.7")) is False
        # 配置了内部密钥则必须匹配（不匹配拒绝，local 也不例外）
        mp.setenv("INTERNAL_HEALTH_KEY", "secret")
        assert _internal_diagnostics_authorized(_StubRequest({"X-Internal-Health-Key": "secret"})) is True
        assert _internal_diagnostics_authorized(_StubRequest({"X-Internal-Health-Key": "wrong"})) is False
        assert _internal_diagnostics_authorized(_StubRequest()) is False


def test_health_ai_chat_diagnostics_endpoint_auth(monkeypatch):
    """/health/ai-chat 与 /health/deps：local+代理转发头（FRP 场景）必须 401，密钥可 200。"""
    from app import app
    from config import settings

    monkeypatch.setenv("INTERNAL_HEALTH_KEY", "diag-secret")
    client = TestClient(app)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "APP_ENV", "local")
        # FRP 场景：APP_ENV=local 但请求经公网代理转发 → 不得公开内部诊断（旧行为 200，缺陷复现）
        for path in ("/health/ai-chat", "/health/deps"):
            resp = client.get(path, headers={"X-Forwarded-For": "203.0.113.7"})
            assert resp.status_code == 401, f"{path} 对转发请求必须 401，实际 {resp.status_code}"
        # 合法内部密钥 → 200 且返回 16 项清单
        resp = client.get("/health/ai-chat", headers={"X-Internal-Health-Key": "diag-secret"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert CHECKLIST_KEYS <= set(data)
        assert READINESS_KEYS <= set(data["readiness"])


def test_health_ready_tiers_do_not_stop_business(monkeypatch):
    """/health/ready 分层就绪：AI 依赖故障返回 200（不停用普通业务）；核心（DB/Schema）故障才 503。"""
    import modules.ops.health_diagnostics as hd
    from app import app

    def _fake(**_kw):
        base = dict.fromkeys(CHECKLIST_KEYS, True)
        base["evaluationWorkerAlive"] = "unknown"
        base["oldestQueuedTaskAgeSeconds"] = None
        base["oldestRunningTaskAgeSeconds"] = None
        base["securityMaintenanceLastSuccess"] = None
        base["readiness"] = {
            "serviceAlive": True,
            "businessReady": True,
            "aiChatReady": False,  # Agent 故障
            "aiEvalReady": True,
            "securityDeliveryReady": True,
        }
        return base

    client = TestClient(app)
    monkeypatch.setattr(hd, "collect_ai_chat_health", _fake)
    resp = client.get("/health/ready")
    assert resp.status_code == 200, "AI 对话层故障不得 503 停用普通业务"
    tiers = resp.json()["data"]["tiers"]
    assert tiers["businessReady"] is True
    assert tiers["aiChatReady"] is False

    def _fake_core_down(**_kw):
        out = _fake()
        out["databaseReady"] = False
        out["readiness"] = {**out["readiness"], "businessReady": False}
        return out

    monkeypatch.setattr(hd, "collect_ai_chat_health", _fake_core_down)
    resp = client.get("/health/ready")
    assert resp.status_code == 503, "核心依赖（DB）故障必须 503"
