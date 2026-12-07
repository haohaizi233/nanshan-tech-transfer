"""Phase P5-P8-R2 Batch B: 线索来源核验、可信归因漏斗与统一项目立项测试。"""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from core.errors import BizError
from core.resource_scope import ResourceScope
from modules.transfer_ops import service as transfer_svc
from modules.transfer_ops.source_resolver import resolve_and_verify_lead_source


def _org_scope(user_id: int = 10, org_id: int = 1) -> ResourceScope:
    return ResourceScope(
        user_id=user_id,
        data_scope="org",
        organization_ids=(org_id,),
        is_platform_wide=False,
        role_code="org_admin",
    )


def _platform_scope(user_id: int = 1) -> ResourceScope:
    return ResourceScope(
        user_id=user_id,
        data_scope="all",
        organization_ids=(),
        is_platform_wide=True,
        role_code="platform_admin",
    )


class _ResolverCur:
    def __init__(self, *, fact=None, coop=None, attr=None, match_task=None, is_member=True):
        self.fact = fact
        self.coop = coop
        self.attr = attr
        self.match_task = match_task
        self.is_member = is_member
        self._last_sql = ""

    def execute(self, sql, params=()):
        self._last_sql = sql

    def fetchone(self):
        sql = self._last_sql
        if "FROM ai_recommendation_fact" in sql:
            return self.fact
        if "FROM ai_cooperation_attribution" in sql:
            return self.attr
        if "FROM bidirectional_match_task" in sql:
            return self.match_task
        if "FROM organization_membership" in sql:
            return {"1": 1} if self.is_member else None
        return None


def test_b01_manual_lead_forbids_forged_recommendation_or_source(monkeypatch):
    monkeypatch.setattr("modules.transfer_ops.source_resolver.verify_linked_content", lambda *a, **kw: {"id": 1})
    cur = _ResolverCur()
    with pytest.raises(BizError) as exc:
        resolve_and_verify_lead_source(
            cur,
            _org_scope(),
            {"sourceType": "manual", "recommendationId": "rec-fake", "achievementId": 10},
            org_id=1,
        )
    assert exc.value.http_status == 400

    res = resolve_and_verify_lead_source(
        cur,
        _org_scope(),
        {"sourceType": "manual", "achievementId": 10},
        org_id=1,
    )
    assert res["attributionChannel"] == "manual"
    assert res["attributionVerified"] is True
    assert res["recommendationId"] is None


def test_b01_ai_recommendation_validates_fact_and_target_match(monkeypatch):
    monkeypatch.setattr("modules.transfer_ops.source_resolver.verify_linked_content", lambda *a, **kw: {"id": 1})

    # Missing fact -> 404
    with pytest.raises(BizError) as exc_404:
        resolve_and_verify_lead_source(
            _ResolverCur(fact=None),
            _org_scope(),
            {"sourceType": "ai_recommendation", "recommendationId": "rec-none", "achievementId": 88},
            org_id=1,
        )
    assert exc_404.value.http_status == 404

    # Target mismatch -> 400
    fact = {
        "recommendation_id": "rec-1",
        "user_id": 10,
        "status": "completed",
        "valid_cards": [{"type": "achievement", "id": 77}],
    }
    with pytest.raises(BizError) as exc_mismatch:
        resolve_and_verify_lead_source(
            _ResolverCur(fact=fact),
            _org_scope(),
            {"sourceType": "ai_recommendation", "recommendationId": "rec-1", "achievementId": 88},
            org_id=1,
        )
    assert exc_mismatch.value.http_status == 400

    # Valid -> verified ai_recommendation
    ok = resolve_and_verify_lead_source(
        _ResolverCur(fact=fact),
        _org_scope(),
        {"sourceType": "ai_recommendation", "recommendationId": "rec-1", "achievementId": 77},
        org_id=1,
    )
    assert ok["attributionChannel"] == "ai_recommendation"
    assert ok["attributionVerified"] is True


def test_b01_bidirectional_match_validates_task_completion_scope_and_results(monkeypatch):
    monkeypatch.setattr("modules.transfer_ops.source_resolver.verify_linked_content", lambda *a, **kw: {"id": 1})

    # Wrong org -> 403
    task_other_org = {
        "id": 9,
        "status": "completed",
        "org_id": 999,
        "source_type": "achievement",
        "source_id": 50,
        "results_json": [{"targetType": "demand", "targetId": 60}],
    }
    with pytest.raises(BizError) as exc_403:
        resolve_and_verify_lead_source(
            _ResolverCur(match_task=task_other_org),
            _org_scope(org_id=1),
            {"sourceType": "bidirectional_match", "sourceId": 9, "achievementId": 50, "demandId": 60},
            org_id=1,
        )
    assert exc_403.value.http_status == 403

    # Demand not in results_json -> 400
    task_ok_org = {**task_other_org, "org_id": 1}
    with pytest.raises(BizError) as exc_target:
        resolve_and_verify_lead_source(
            _ResolverCur(match_task=task_ok_org),
            _org_scope(org_id=1),
            {"sourceType": "bidirectional_match", "sourceId": 9, "achievementId": 50, "demandId": 999},
            org_id=1,
        )
    assert exc_target.value.http_status == 400

    # Valid -> verified bidirectional_match
    ok = resolve_and_verify_lead_source(
        _ResolverCur(match_task=task_ok_org),
        _org_scope(org_id=1),
        {"sourceType": "bidirectional_match", "sourceId": 9, "achievementId": 50, "demandId": 60},
        org_id=1,
    )
    assert ok["attributionChannel"] == "bidirectional_match"
    assert ok["attributionVerified"] is True


def test_b02_funnel_uses_verified_attribution_only_and_exposes_breakdown(monkeypatch):
    executed_sqls: list[str] = []

    class _FunnelCur:
        def __init__(self):
            self._sql = ""

        def execute(self, sql, params=()):
            self._sql = sql
            executed_sqls.append(sql)

        def fetchone(self):
            if "to_regclass" in self._sql:
                return {"rel": "ok"}
            if "attribution_verified = TRUE" in self._sql:
                return {"c": 3}
            return {"c": 10, "ai_c": 2}

        def fetchall(self):
            if "GROUP BY channel_bucket" in self._sql:
                return [
                    {"channel_bucket": "ai_recommendation", "c": 3},
                    {"channel_bucket": "bidirectional_match", "c": 2},
                    {"channel_bucket": "manual", "c": 4},
                    {"channel_bucket": "unverified", "c": 1},
                ]
            return []

    @contextmanager
    def _fake_cur():
        yield _FunnelCur()

    monkeypatch.setattr(transfer_svc, "get_cursor", _fake_cur)
    monkeypatch.setattr(transfer_svc, "resolve_transfer_scope", lambda actor: _platform_scope())
    funnel = transfer_svc.get_transfer_funnel({"userId": 1, "roleCode": "platform_admin"})
    assert funnel["attributionBreakdown"] == {
        "ai_recommendation": 3,
        "bidirectional_match": 2,
        "organic": 0,
        "manual": 4,
        "unverified": 1,
    }
    assert any("attribution_verified = TRUE" in s for s in executed_sqls)
    assert not any("AND recommendation_id IS NOT NULL" in s for s in executed_sqls)


def test_b03_convert_lead_blocks_duplicate_conversion_and_conflicting_resource_override(monkeypatch):
    lead_row = {
        "id": 55,
        "org_id": 1,
        "manager_user_id": 10,
        "achievement_id": 77,
        "demand_id": None,
        "stage": "negotiating",
        "summary": "测试转化线索",
        "source_type": "manual",
        "source_id": None,
    }

    class _ProjCur:
        def __init__(self, *, already_converted: bool = False):
            self.already_converted = already_converted
            self._sql = ""

        def execute(self, sql, params=()):
            self._sql = sql

        def fetchone(self):
            if "FROM transfer_project WHERE lead_id" in self._sql:
                return {"id": 900} if self.already_converted else None
            return None

    monkeypatch.setattr(transfer_svc, "assert_org_writable", lambda cur, scope, oid: 1)
    monkeypatch.setattr(transfer_svc, "assert_manager_assignable", lambda cur, scope, mid, oid: 10)
    monkeypatch.setattr(transfer_svc, "verify_linked_content", lambda *a, **kw: {"id": 1})

    # Duplicate conversion -> 409
    with pytest.raises(BizError) as exc_dup:
        transfer_svc._create_project_in_tx(
            _ProjCur(already_converted=True),
            {"userId": 10},
            _org_scope(),
            {"title": "重复立项"},
            lead_row=lead_row,
            is_conversion=True,
        )
    assert exc_dup.value.http_status == 409

    # Overriding achievementId to conflicting value -> 400
    with pytest.raises(BizError) as exc_conflict:
        transfer_svc._create_project_in_tx(
            _ProjCur(already_converted=False),
            {"userId": 10},
            _org_scope(),
            {"title": "篡改成果", "achievementId": 999},
            lead_row=lead_row,
            is_conversion=True,
        )
    assert exc_conflict.value.http_status == 400
