"""Phase P4 全量测试（Batch A-F）：RBAC、平台配置、第三方服务、推荐策略/词库/实验室/反馈及覆盖率门禁。"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from core.middleware import admin_identity, identity  # noqa: E402


def _admin_user():
    return {"userId": 32, "userNo": "ADMINADMIN", "roles": ["admin"]}


def _normal_user():
    return {"userId": 100, "userNo": "U202600100", "roles": ["user"]}


class _SeqCursor:
    """按 SQL 关键字或预设队列返回模拟数据库结果，覆盖完整分支路径。"""

    def __init__(self, *, one_fn=None, all_fn=None):
        self._one_fn = one_fn
        self._all_fn = all_fn
        self._sql = ""
        self._params = None

    def execute(self, sql, params=None):
        self._sql = sql
        self._params = params

    def fetchone(self):
        if self._one_fn:
            return self._one_fn(self._sql, self._params)
        return None

    def fetchall(self):
        if self._all_fn:
            return self._all_fn(self._sql, self._params)
        return []


def _make_cm(cursor):
    @contextmanager
    def _cm(commit=False):
        yield cursor

    return _cm


def test_p4_full_requires_auth():
    client = TestClient(app)
    for method, path in (
        ("GET", "/api/tech-transfer/v1/admin/system/roles"),
        ("GET", "/api/tech-transfer/v1/admin/system/administrators"),
        ("GET", "/api/tech-transfer/v1/admin/system/config"),
        ("GET", "/api/tech-transfer/v1/admin/system/integrations"),
        ("GET", "/api/tech-transfer/v1/admin/ai/strategies"),
        ("GET", "/api/tech-transfer/v1/admin/ai/taxonomy"),
        ("GET", "/api/tech-transfer/v1/admin/ai/feedback"),
        ("POST", "/api/tech-transfer/v1/ai/recommendations/t1/feedback"),
    ):
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} expected 401, got {resp.status_code}"


def test_rbac_roles_and_administrators_full_flow(monkeypatch):
    from modules.system_management import rbac

    now = datetime.now(UTC)

    def _one(sql, params):
        if "FROM admin_user_role aur" in sql and "WHERE aur.user_id" in sql:
            return {
                "user_id": 50,
                "user_no": "U202600050",
                "user_status": "active",
                "session_version": 2,
                "last_login_at": now,
                "display_name": "测试运营",
                "phone": "13800138000",
                "email": "ops@example.com",
                "role_code": "super_admin",
                "role_name": "超级管理员",
                "permissions": ["*"],
                "aur_status": "active",
                "role_status": "active",
                "department": "运营部",
                "data_scope": "all",
                "status": "active",
                "grant_reason": "日常运营",
                "granted_at": now,
            }
        if "SELECT 1 FROM admin_role WHERE code" in sql:
            return None
        if "SELECT * FROM admin_role WHERE code" in sql:
            return {
                "code": "ops_custom",
                "name": "自定义运营",
                "description": "",
                "permissions": ["business.read"],
                "status": "active",
            }
        if "SELECT code, permissions, status FROM admin_role" in sql:
            return {"code": "platform_operator", "permissions": ["business.read"], "status": "active"}
        if "SELECT id, user_no, status, deleted_at FROM app_user" in sql:
            return {"id": 50, "user_no": "U202600050", "status": "active", "deleted_at": None}
        if "SELECT role_code, status FROM admin_user_role" in sql:
            return None
        if (
            "SELECT * FROM admin_user_role WHERE user_id" in sql
            or "SELECT user_id, role_code FROM admin_user_role" in sql
        ):
            return {
                "user_id": 50,
                "role_code": "platform_operator",
                "department": "运营部",
                "data_scope": "all",
                "status": "active",
            }
        if "SELECT user_id FROM admin_user_role WHERE user_id" in sql:
            return {"user_id": 50}
        if "COUNT(*) AS total" in sql:
            return {"total": 2, "active_cnt": 2, "disabled_cnt": 0, "sec_pending": 0}
        return {"user_id": 50}

    def _all(sql, params):
        if "FROM admin_role r" in sql:
            return [
                {
                    "code": "super_admin",
                    "name": "超级管理员",
                    "description": "",
                    "is_builtin": True,
                    "permissions": ["*"],
                    "status": "active",
                    "member_count": 1,
                    "updated_at": now,
                },
                {
                    "code": "platform_operator",
                    "name": "平台运营员",
                    "description": "",
                    "is_builtin": True,
                    "permissions": ["business.read"],
                    "status": "active",
                    "member_count": 1,
                    "updated_at": now,
                },
            ]
        if "FROM admin_user_role aur" in sql:
            return [
                {
                    "user_id": 50,
                    "user_no": "U202600050",
                    "user_status": "active",
                    "last_login_at": now,
                    "display_name": "测试运营",
                    "phone": "13800138000",
                    "email": "ops@example.com",
                    "role_code": "platform_operator",
                    "role_name": "平台运营员",
                    "department": "运营部",
                    "data_scope": "all",
                    "status": "active",
                    "grant_reason": "日常运营",
                    "granted_at": now,
                    "active_sessions": 1,
                }
            ]
        if "FROM auth_session" in sql:
            return [{"sid": "sess-1234567890", "status": "active", "created_at": now, "last_seen_at": now}]
        return []

    cur = _SeqCursor(one_fn=_one, all_fn=_all)
    monkeypatch.setattr(rbac, "get_cursor", _make_cm(cur))
    monkeypatch.setattr("db.get_cursor", _make_cm(cur))
    monkeypatch.setattr(rbac, "require_admin_step_up", lambda *a, **kw: {"id": 999})
    monkeypatch.setattr(rbac, "audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(rbac.auth_cache, "invalidate_user", lambda uid: None)

    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        assert client.get("/api/tech-transfer/v1/admin/system/permissions").status_code == 200
        assert len(client.get("/api/tech-transfer/v1/admin/system/roles").json()["data"]["list"]) == 2
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/system/roles",
                json={"code": "ops_custom", "name": "自定义", "permissions": ["business.read"]},
            ).status_code
            == 201
        )
        assert (
            client.patch(
                "/api/tech-transfer/v1/admin/system/roles/ops_custom",
                json={"name": "自定义2", "permissions": ["business.read", "audit.read"]},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                "/api/tech-transfer/v1/admin/system/roles/super_admin",
                json={"name": "hack"},
            ).status_code
            == 403
        )

        adm_list = client.get("/api/tech-transfer/v1/admin/system/administrators?keyword=50").json()["data"]
        assert adm_list["list"][0]["maskedPhone"] == "138****8000"
        assert adm_list["list"][0]["maskedEmail"] == "op***@example.com"

        assert (
            client.post(
                "/api/tech-transfer/v1/admin/system/administrators",
                json={"userNoOrId": "50", "roleCode": "platform_operator", "reason": "授权"},
            ).status_code
            == 201
        )
        assert client.get("/api/tech-transfer/v1/admin/system/administrators/50").status_code == 200
        assert (
            client.patch(
                "/api/tech-transfer/v1/admin/system/administrators/50",
                json={"roleCode": "platform_operator", "dataScope": "org"},
            ).status_code
            == 200
        )
        assert client.post("/api/tech-transfer/v1/admin/system/administrators/50/disable", json={}).status_code == 200
        assert client.post("/api/tech-transfer/v1/admin/system/administrators/50/enable").status_code == 200
        assert client.post("/api/tech-transfer/v1/admin/system/administrators/50/revoke-sessions").status_code == 200
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_last_super_admin_protection(monkeypatch):
    from modules.system_management import rbac

    def _one(s, p):
        if "FROM admin_user_role aur" in s:
            return {
                "role_code": "super_admin",
                "data_scope": "all",
                "aur_status": "active",
                "authorization_version": 1,
                "permissions": ["*"],
                "role_status": "active",
            }
        return {"user_id": 32, "role_code": "super_admin", "status": "active"}

    cur = _SeqCursor(
        one_fn=_one,
        all_fn=lambda s, p: [{"user_id": 32}] if "FROM admin_user_role aur" in s else [],
    )
    monkeypatch.setattr(rbac, "get_cursor", _make_cm(cur))
    monkeypatch.setattr("db.get_cursor", _make_cm(cur))
    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        resp = client.post("/api/tech-transfer/v1/admin/system/administrators/32/disable", json={"reason": "test"})
        assert resp.status_code == 409
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_platform_config_integrations_and_maintenance(monkeypatch):
    from modules.system_management import config_service as cfg_svc

    now = datetime.now(UTC)

    def _one(sql, params):
        if "WHERE status = 'published'" in sql:
            return {
                "id": 1,
                "version_no": "cfg-v1.0.0",
                "status": "published",
                "config_data": {"platformName": "南山科转通"},
                "change_reason": "init",
                "published_at": now,
                "created_at": now,
            }
        if "WHERE status = 'draft'" in sql or "WHERE id = %s FOR UPDATE" in sql:
            if "system_maintenance_notice" in sql:
                return {"id": 1, "title": "维护通知", "content": "内容", "scope": "all", "status": "draft"}
            if "rollback" in sql or (params and params[0] == 1):
                return {
                    "id": 1,
                    "version_no": "cfg-v1.0.0",
                    "status": "retired",
                    "config_data": {"platformName": "南山科转通"},
                    "change_reason": "old",
                    "published_at": now,
                    "created_at": now,
                }
            return {
                "id": 2,
                "version_no": "cfg-draft-1",
                "status": "draft",
                "config_data": {"platformName": "南山科转通"},
                "change_reason": "edit",
                "published_at": None,
                "created_at": now,
            }
        if "INSERT INTO platform_config_version" in sql:
            return {
                "id": 2,
                "version_no": "cfg-draft-1",
                "status": "draft",
                "config_data": {"platformName": "南山科转通"},
                "change_reason": "edit",
                "published_at": None,
                "created_at": now,
            }
        if "UPDATE platform_config_version" in sql:
            return {
                "id": 2,
                "version_no": "cfg-v2",
                "status": "published",
                "config_data": {"platformName": "南山科转通"},
                "change_reason": "pub",
                "published_at": now,
                "created_at": now,
            }
        if "INSERT INTO system_maintenance_notice" in sql or "UPDATE system_maintenance_notice" in sql:
            return {"id": 1, "title": "维护通知", "content": "内容", "scope": "all", "status": "published"}
        if "to_regclass" in sql:
            return {"rel": "auth_challenge"}
        return None

    def _all(sql, params):
        if "FROM platform_config_version" in sql:
            return [
                {
                    "id": 1,
                    "version_no": "cfg-v1.0.0",
                    "status": "published",
                    "config_data": {"platformName": "南山科转通"},
                    "change_reason": "init",
                    "published_at": now,
                    "created_at": now,
                }
            ]
        if "FROM system_maintenance_notice" in sql:
            return [
                {"id": 1, "title": "维护", "content": "c", "scope": "all", "status": "published", "created_at": now}
            ]
        if "FROM auth_challenge" in sql:
            return [
                {"channel": "sms", "accepted_cnt": 3, "failed_cnt": 0, "verified_cnt": 2},
                {"channel": "email", "accepted_cnt": 1, "failed_cnt": 0, "verified_cnt": 1},
            ]
        return []

    cur = _SeqCursor(one_fn=_one, all_fn=_all)
    monkeypatch.setattr(cfg_svc, "get_cursor", _make_cm(cur))
    monkeypatch.setattr(cfg_svc, "audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(cfg_svc, "require_admin_step_up", lambda *a, **kw: {"id": 999})

    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        assert client.get("/api/tech-transfer/v1/platform/config").status_code == 200
        assert client.get("/api/tech-transfer/v1/admin/system/config").status_code == 200
        assert (
            client.post("/api/tech-transfer/v1/admin/system/config/drafts", json={"changeReason": "test"}).status_code
            == 201
        )
        assert (
            client.patch("/api/tech-transfer/v1/admin/system/config/drafts/2", json={"changeReason": "upd"}).status_code
            == 200
        )
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/system/config/drafts/2/publish", json={"changeReason": "pub"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/system/config/versions/1/rollback", json={"reason": "rb"}
            ).status_code
            == 200
        )

        integ = client.get("/api/tech-transfer/v1/admin/system/integrations")
        assert integ.status_code == 200
        assert "SMTP_PASSWORD" not in integ.text
        for svc_id in ("sendcloud_sms", "sendcloud_email", "ai_model_service", "redis", "file_storage", "wechat_auth"):
            assert client.post(f"/api/tech-transfer/v1/admin/system/integrations/{svc_id}/check").status_code == 200
        assert client.post("/api/tech-transfer/v1/admin/system/integrations/unknown/check").status_code == 404

        assert client.get("/api/tech-transfer/v1/admin/system/maintenance").status_code == 200
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/system/maintenance", json={"title": "公告", "status": "draft"}
            ).status_code
            == 201
        )
        assert (
            client.patch("/api/tech-transfer/v1/admin/system/maintenance/1", json={"status": "published"}).status_code
            == 200
        )
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_recommendation_ops_strategy_taxonomy_lab_and_feedback(monkeypatch):
    from modules.recommendation_ops import ops_service
    from modules.recommendation_ops import service as rec_svc

    now = datetime.now(UTC)
    strat_state = {"for_rollback": False}

    def _one(sql, params):
        if "to_regclass('ai_recommendation_impression')" in sql:
            return {
                "imp": "ai_recommendation_impression",
                "evt": "product_event",
                "attr": "ai_cooperation_attribution",
                "coop": "cooperation_intent",
            }
        if "to_regclass('ai_recommendation_fact')" in sql:
            return {"rel": "ai_recommendation_fact"}
        if "to_regclass" in sql:
            return {"rel": "ai_chat_turn"}
        if "exact_cnt" in sql:
            return {"exact_cnt": 1, "est_cnt": 0, "exact_avg_ms": 1000.0, "exact_p95_ms": 1000.0}
        if "exposed_cnt" in sql:
            return {"exposed_cnt": 1, "clicked_cnt": 1, "coop_cnt": 0}
        if "FROM ai_strategy_version" in sql:
            return {
                "id": 1,
                "version_no": "v1.0.0-default",
                "name": "默认策略",
                "status": "retired" if strat_state["for_rollback"] else "draft",
                "params": {"titleWeight": 5, "bodyWeight": 3, "defaultTopK": 5, "maxTopK": 10},
                "change_reason": "r",
                "published_at": now,
                "created_at": now,
            }
        if "INSERT INTO ai_strategy_version" in sql or "UPDATE ai_strategy_version" in sql:
            return {
                "id": 2,
                "version_no": "v1.2",
                "name": "新策略",
                "status": "published",
                "params": {"titleWeight": 6},
                "change_reason": "r",
                "published_at": now,
                "created_at": now,
            }
        if "SELECT 1 FROM ai_taxonomy_term" in sql:
            return None
        if "FROM ai_taxonomy_term" in sql or "INSERT INTO ai_taxonomy_term" in sql or "UPDATE ai_taxonomy_term" in sql:
            return {
                "id": 1,
                "standard_term": "机器视觉",
                "category": "智能制造",
                "relation_type": "synonym",
                "synonyms": ["Machine Vision"],
                "related_terms": ["AOI"],
                "en_abbr": "MV",
                "en_name": "Machine Vision",
                "enabled": True,
                "updated_at": now,
            }
        if "INSERT INTO ai_lab_run" in sql:
            return {"id": 9, "created_at": now}
        if "FROM ai_chat_turn" in sql and "WHERE turn_id" in sql:
            return {
                "turn_id": "turn-1",
                "user_id": 100,
                "status": "completed",
                "user_message": "找机器视觉成果 13800138000",
                "reply": "推荐如下",
                "cards": [{"id": 1, "title": "视觉检测系统"}],
                "error_code": None,
                "error_message": None,
                "error_status": None,
                "execution_mode": "durable",
                "stage": "completed",
                "created_at": now - timedelta(seconds=2),
                "updated_at": now,
            }
        if "INSERT INTO ai_recommendation_feedback" in sql:
            return {"id": 5, "status": "pending"}
        if "FROM ai_recommendation_feedback" in sql:
            return {
                "id": 5,
                "turn_id": "turn-1",
                "result_id": "1",
                "user_message": "找机器视觉成果",
                "status": "pending",
                "root_cause": "data_quality",
            }
        if "UPDATE ai_recommendation_feedback" in sql:
            return {"id": 5, "status": "resolved", "root_cause": "data_quality"}
        if "INSERT INTO ai_eval_sample" in sql:
            return {"id": 7, "query_summary": "找机器视觉成果", "relevance_grade": 3}
        if "COUNT(*) AS c" in sql:
            return {"c": 1}
        return {"pending_cnt": 1, "processing_cnt": 0, "resolved_cnt": 0, "rejected_cnt": 0}

    def _all(sql, params):
        if "FROM ai_chat_turn" in sql and "recommendation_id = %s" in sql:
            return [
                {
                    "id": 1,
                    "turn_id": "turn-1",
                    "recommendation_id": "rec-turn-1",
                    "status": "succeeded",
                    "cards": [{"id": 1, "card_type": "achievement"}],
                }
            ]
        if "FROM ai_strategy_version" in sql:
            return [
                {
                    "id": 1,
                    "version_no": "v1.0.0-default",
                    "name": "默认策略",
                    "status": "published",
                    "params": {"titleWeight": 5},
                    "change_reason": "",
                    "published_at": now,
                    "created_at": now,
                }
            ]
        if "FROM ai_taxonomy_term" in sql:
            return [
                {
                    "id": 1,
                    "standard_term": "机器视觉",
                    "category": "智能制造",
                    "relation_type": "synonym",
                    "synonyms": ["Machine Vision"],
                    "related_terms": ["AOI"],
                    "en_abbr": "MV",
                    "en_name": "",
                    "enabled": True,
                    "updated_at": now,
                }
            ]
        if "FROM achievement t" in sql or "FROM demand t" in sql:
            return [
                {"id": 101, "title": "工业视觉检测系统", "org_name": "深圳大学", "status": "published", "score": 10}
            ]
        if "FROM ai_lab_run" in sql:
            return [
                {
                    "id": 9,
                    "run_type": "single",
                    "query_text": "机器视觉",
                    "scene": "achievement",
                    "ver_a": "v1",
                    "ver_b": "-",
                    "latency_ms": 12.5,
                    "created_at": now,
                }
            ]
        if "FROM ai_recommendation_feedback" in sql:
            return [
                {
                    "id": 5,
                    "turn_id": "turn-1",
                    "user_message": "机器视觉",
                    "feedback_type": "unhelpful",
                    "reason_code": "irrelevant",
                    "comment": "",
                    "result_id": "1",
                    "status": "pending",
                    "root_cause": "",
                    "resolution_note": "",
                    "sample_cnt": 0,
                    "created_at": now,
                }
            ]
        if "FROM ai_eval_sample" in sql:
            return [
                {
                    "id": 7,
                    "dataset_version": "v1",
                    "query_summary": "机器视觉",
                    "relevance_grade": 3,
                    "source_fb_id": 5,
                    "created_at": now,
                }
            ]
        if "GROUP BY 1, 2, 3" in sql:
            return [
                {
                    "day_key": now.strftime("%Y-%m-%d"),
                    "raw_status": "completed",
                    "has_results": 1,
                    "cnt": 1,
                }
            ]
        if "FROM ai_chat_turn" in sql:
            return [
                {
                    "turn_id": "turn-1",
                    "status": "completed",
                    "user_message": "找机器视觉成果",
                    "cards": [{"id": 1, "title": "视觉检测"}],
                    "error_code": None,
                    "error_message": None,
                    "execution_mode": "durable",
                    "stage": "completed",
                    "created_at": now - timedelta(seconds=1),
                    "updated_at": now,
                }
            ]
        if "FROM product_event" in sql:
            return [{"event_name": "recommendation_impression", "cnt": 1}]
        return []

    cur = _SeqCursor(one_fn=_one, all_fn=_all)
    monkeypatch.setattr(ops_service, "get_cursor", _make_cm(cur))
    monkeypatch.setattr(ops_service, "require_admin_step_up", lambda *a, **kw: {"id": 999})
    monkeypatch.setattr(ops_service, "audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(ops_service, "record_product_event", lambda *a, **kw: True)
    from modules.ops import health_diagnostics

    monkeypatch.setattr(rec_svc, "get_cursor", _make_cm(cur))
    monkeypatch.setattr(
        health_diagnostics,
        "collect_ai_chat_health_cached",
        lambda: {"readiness": {"aiChatReady": True}, "agentReachable": True, "chatWorkerAlive": True},
    )

    app.dependency_overrides[admin_identity] = _admin_user
    app.dependency_overrides[identity] = _normal_user
    try:
        client = TestClient(app)
        assert (
            client.get("/api/tech-transfer/v1/admin/ai/overview?days=7").json()["data"]["metrics"]["completedCount"]
            == 1
        )
        assert (
            client.get("/api/tech-transfer/v1/admin/ai/recommendations?status=completed&keyword=turn").status_code
            == 200
        )
        det = client.get("/api/tech-transfer/v1/admin/ai/recommendations/turn-1")
        assert det.status_code == 200
        assert "13800138000" not in det.text

        assert client.get("/api/tech-transfer/v1/admin/ai/funnel").status_code == 200
        assert client.get("/api/tech-transfer/v1/admin/ai/usage").json()["data"]["usageSource"] == "unavailable"

        assert client.get("/api/tech-transfer/v1/admin/ai/strategies").status_code == 200
        assert (
            client.post("/api/tech-transfer/v1/admin/ai/strategies", json={"name": "S2", "params": {}}).status_code
            == 201
        )
        assert client.patch("/api/tech-transfer/v1/admin/ai/strategies/1", json={"name": "S2"}).status_code == 200
        assert client.post("/api/tech-transfer/v1/admin/ai/strategies/1/validate").status_code == 200
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/ai/strategies/1/publish",
                json={"reason": "go", "expectedActiveVersion": "v1.0.0-default"},
            ).status_code
            == 200
        )
        strat_state["for_rollback"] = True
        assert (
            client.post("/api/tech-transfer/v1/admin/ai/strategies/1/rollback", json={"reason": "rb"}).status_code
            == 200
        )

        assert client.get("/api/tech-transfer/v1/admin/ai/taxonomy").status_code == 200
        assert (
            client.post("/api/tech-transfer/v1/admin/ai/taxonomy", json={"standardTerm": "机器视觉"}).status_code == 201
        )
        assert client.patch("/api/tech-transfer/v1/admin/ai/taxonomy/1", json={"enabled": False}).status_code == 200
        assert (
            client.post("/api/tech-transfer/v1/admin/ai/taxonomy/test", json={"query": "机器视觉检测"}).status_code
            == 200
        )
        assert client.delete("/api/tech-transfer/v1/admin/ai/taxonomy/1").status_code == 200

        assert (
            client.post(
                "/api/tech-transfer/v1/admin/ai/lab/runs", json={"query": "机器视觉", "strategyId": 1}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/ai/lab/comparisons",
                json={"query": "机器视觉", "strategyAId": 1, "strategyBId": 1},
            ).status_code
            == 200
        )
        assert client.get("/api/tech-transfer/v1/admin/ai/lab/runs").status_code == 200

        assert (
            client.post(
                "/api/tech-transfer/v1/ai/recommendations/turn-1/impressions",
                json={"targetType": "achievement", "targetId": 1},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/tech-transfer/v1/ai/recommendations/turn-1/feedback",
                json={"feedbackType": "unhelpful", "reasonCode": "irrelevant"},
            ).status_code
            == 200
        )
        assert client.get("/api/tech-transfer/v1/admin/ai/feedback").status_code == 200
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/ai/feedback/5/handle",
                json={"status": "resolved", "rootCause": "data_quality"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/tech-transfer/v1/admin/ai/feedback/5/create-sample", json={"relevanceGrade": 3}
            ).status_code
            == 201
        )
        assert client.get("/api/tech-transfer/v1/admin/ai/samples").status_code == 200
    finally:
        app.dependency_overrides.pop(admin_identity, None)
        app.dependency_overrides.pop(identity, None)


def test_feedback_ownership_enforced(monkeypatch):
    from modules.recommendation_ops import ops_service

    cur = _SeqCursor(one_fn=lambda s, p: None)
    monkeypatch.setattr(ops_service, "get_cursor", _make_cm(cur))
    app.dependency_overrides[identity] = _normal_user
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/tech-transfer/v1/ai/recommendations/turn-other/feedback",
            json={"feedbackType": "unhelpful", "reasonCode": "irrelevant"},
        )
        assert resp.status_code in (403, 404)
    finally:
        app.dependency_overrides.pop(identity, None)
