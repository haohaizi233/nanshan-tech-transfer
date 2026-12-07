"""Phase P7 tests: transfer workbench, lead state machine, bidirectional match, project milestones, and funnel."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app import app
from core.errors import BizError
from modules.transfer_ops.service import (
    build_organization_profile,
    compute_bidirectional_matches,
    compute_transfer_funnel,
    create_lead,
    create_or_get_match_task,
    should_dispatch_notification,
    transition_lead,
    validate_lead_transition,
    validate_project_transition,
)
from tools.ci_quality_gates import check_migrations


def test_p7_migration_052_exists_and_passes_gate():
    mig_dir = Path(__file__).resolve().parent.parent / "migrations" / "pg"
    ok, errors = check_migrations(mig_dir)
    assert ok, f"Migration errors: {errors}"
    sql = (mig_dir / "052_phase_p7_transfer_workbench.sql").read_text(encoding="utf-8")
    for table in (
        "transfer_lead",
        "transfer_lead_followup",
        "transfer_project",
        "transfer_project_milestone",
        "bidirectional_match_task",
        "notification_preference",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql


def test_lead_and_project_state_machines_enforce_legal_transitions():
    validate_lead_transition("new", "contacted")
    validate_lead_transition("negotiating", "project_converted")
    with pytest.raises(BizError):
        validate_lead_transition("new", "closed_won")
    with pytest.raises(BizError):
        validate_lead_transition("closed_won", "contacted")

    validate_project_transition("initiated", "diligence")
    with pytest.raises(BizError):
        validate_project_transition("completed", "executing")


def test_create_and_transition_lead_records_followup_and_audit():
    cur = MagicMock()
    cur.fetchone.side_effect = [
        {"id": 7, "status": "active"},
        {"id": 11, "source_type": "ai_recommendation", "stage": "new", "version": 1, "summary": "视觉质检跟进"},
        {"id": 11, "stage": "new", "org_id": 2, "version": 1},
        {"id": 11, "source_type": "ai_recommendation", "stage": "contacted", "version": 2, "summary": "视觉质检跟进"},
    ]
    actor = {"userId": 7, "userNo": "U007", "isPlatformAdmin": True}
    with (
        patch("modules.transfer_ops.service.get_cursor") as mock_gc,
        patch("modules.transfer_ops.service.audit_record") as mock_audit,
        patch(
            "modules.transfer_ops.service.resolve_and_verify_lead_source",
            return_value={
                "sourceType": "ai_recommendation",
                "sourceId": "rec_1",
                "recommendationId": "rec_1",
                "achievementId": 1,
                "demandId": None,
                "cooperationIntentId": None,
                "orgId": 2,
                "attributionChannel": "ai_recommendation",
                "attributionVerified": True,
            },
        ),
    ):
        mock_gc.return_value.__enter__ = MagicMock(return_value=cur)
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)

        created = create_lead(
            actor, {"sourceType": "ai_recommendation", "summary": "视觉质检跟进", "recommendationId": "rec_1"}
        )
        assert created["stage"] == "new"

        updated = transition_lead(actor, 11, {"toStage": "contacted", "note": "已电话联系企业负责人", "version": 1})
        assert updated["stage"] == "contacted"
        assert updated["version"] == 2
        assert mock_audit.call_count == 2


def test_bidirectional_match_filters_unpublished_and_same_owner():
    ach = {"id": 1, "title": "工业机器视觉缺陷检测", "tech_intro": "PCB AOI 视觉检测", "owner_user_id": 100}
    candidates = [
        {
            "id": 10,
            "title": "PCB AOI 视觉检测联合研发",
            "status": "published",
            "deleted_at": None,
            "owner_user_id": 200,
        },
        {"id": 11, "title": "PCB AOI 草稿需求", "status": "draft", "deleted_at": None, "owner_user_id": 201},
        {"id": 12, "title": "PCB AOI 同主需求", "status": "published", "deleted_at": None, "owner_user_id": 100},
    ]
    matches = compute_bidirectional_matches("achievement", ach, candidates)
    assert [m["targetId"] for m in matches] == [10]
    assert matches[0]["targetType"] == "demand"


def test_match_task_idempotency_reuses_existing():
    from modules.transfer_ops.service import _match_task_digest

    digest = _match_task_digest("achievement", 1, 2)
    cur = MagicMock()
    cur.fetchone.side_effect = [
        {"id": 1, "title": "视觉系统", "status": "published", "org_id": 2, "owner_user_id": 1, "deleted_at": None},
        {
            "id": 5,
            "idempotency_key": "ach:1:v1",
            "source_type": "achievement",
            "source_id": 1,
            "org_id": 2,
            "request_digest": digest,
            "status": "completed",
            "matched_count": 3,
        },
    ]
    with patch("modules.transfer_ops.service.get_cursor") as mock_gc:
        mock_gc.return_value.__enter__ = MagicMock(return_value=cur)
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)
        res = create_or_get_match_task({"userId": 1, "isPlatformAdmin": True}, "achievement", 1, "ach:1:v1")
    assert res["reused"] is True
    assert res["matchedCount"] == 3


def test_organization_profile_separates_verified_facts_from_ai_tags():
    prof = build_organization_profile(
        {"id": 3, "name": "南山智造研究院", "kind": "research", "status": "active"},
        {"publishedAchievements": 12, "publishedDemands": 4, "completedCooperations": 2},
        ai_tags=["机器视觉", "智能检测"],
    )
    assert prof["verifiedFacts"]["verified"] is True
    assert prof["verifiedFacts"]["publishedAchievements"] == 12
    assert all(tag["verified"] is False and tag["source"] == "ai_inferred" for tag in prof["aiInferredTags"])


def test_notification_preference_opt_out_quiet_hours_cap_and_dedup():
    pref = {
        "allow_match_alerts": True,
        "allow_followup_reminders": False,
        "daily_cap": 3,
        "quiet_hours_start": 22,
        "quiet_hours_end": 8,
    }
    assert should_dispatch_notification(
        pref, category="followup_reminder", sent_today=0, dedup_keys=set(), event_key="e1", current_hour=10
    ) == (False, "opted_out_followup_reminders")
    assert should_dispatch_notification(
        pref, category="match_alert", sent_today=0, dedup_keys={"e1"}, event_key="e1", current_hour=10
    ) == (False, "duplicate_event")
    assert should_dispatch_notification(
        pref, category="match_alert", sent_today=3, dedup_keys=set(), event_key="e2", current_hour=10
    ) == (False, "daily_cap_reached")
    assert should_dispatch_notification(
        pref, category="match_alert", sent_today=1, dedup_keys=set(), event_key="e3", current_hour=23
    ) == (False, "quiet_hours")
    assert should_dispatch_notification(
        pref, category="match_alert", sent_today=1, dedup_keys=set(), event_key="e4", current_hour=14
    ) == (True, "allowed")


def test_transfer_funnel_separates_organic_and_ai_attributed():
    funnel = compute_transfer_funnel(
        {"exposure": 1000, "click": 200, "lead": 40, "cooperation": 15, "project": 8, "closed_won": 4},
        ai_attributed_counts={
            "exposure": 600,
            "click": 150,
            "lead": 25,
            "cooperation": 10,
            "project": 5,
            "closed_won": 3,
        },
    )
    assert funnel["organic"]["lead"] == 15
    assert funnel["aiAttributed"]["lead"] == 25
    assert funnel["rates"]["leadToWonRate"] == 0.1
    assert funnel["rates"]["aiShareOfLeads"] == 0.625


def test_transfer_ops_routes_require_auth():
    client = TestClient(app)
    resp = client.get("/api/tech-transfer/v1/admin/transfer-ops/leads")
    assert resp.status_code == 401
