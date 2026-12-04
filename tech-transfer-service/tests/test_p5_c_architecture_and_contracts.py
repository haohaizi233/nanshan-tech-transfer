"""Phase P5-C architecture governance, cycle elimination, and OpenAPI/TS contract tests."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.platform_config import get_effective_platform_config
from modules.achievement.importer import publish_import_item as importer_publish_import_item
from modules.admin import dashboard as admin_dashboard
from modules.admin import scope as admin_scope
from modules.admin import service as admin_service
from tools.architecture_audit import audit_modules
from tools.export_openapi import export_contracts


def test_architecture_audit_reports_zero_cycles():
    report = audit_modules()
    assert report["moduleCount"] >= 26
    assert report["cycleCount"] == 0, f"Unexpected cycles: {report['cycles']}"


def test_achievement_importer_has_no_admin_dependency():
    importer_path = Path(__file__).resolve().parent.parent / "modules" / "achievement" / "importer.py"
    tree = ast.parse(importer_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("modules.admin")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("modules.admin")


def test_importer_publish_requires_injected_callbacks():
    with pytest.raises(ValueError, match="submit_fn and review_fn"):
        importer_publish_import_item(1, 2, {"userId": 1})


def test_platform_config_reads_defaults_when_no_published_row():
    cur = MagicMock()
    cur.fetchone.return_value = None
    out = get_effective_platform_config(cur=cur)
    assert out["versionNo"] == "default"
    assert out["config"]["maxPendingCooperationPerUser"] >= 1


def test_admin_facade_reexports_scope_and_dashboard():
    assert admin_service.scope_org_ids is admin_scope.scope_org_ids
    assert admin_service.organization_content_scope is admin_scope.organization_content_scope
    assert admin_service._page_args is admin_scope._page_args
    assert admin_service._notification_categories is admin_dashboard._notification_categories

    cur = MagicMock()
    cur.fetchone.return_value = {
        "users": 5,
        "achievements": 4,
        "demands": 3,
        "cooperations": 2,
        "pending_achievements": 1,
        "pending_demands": 0,
        "pending_organization_applications": 0,
        "pending_organization_admin_applications": 0,
        "pending_membership_applications": 0,
        "pending_cooperations": 0,
        "institutions": 2,
    }
    cur.fetchall.side_effect = [[{"status": "published", "c": 4}], [{"status": "published", "c": 3}]]
    with patch("modules.admin.service.get_cursor") as mock_gc:
        mock_gc.return_value.__enter__ = MagicMock(return_value=cur)
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)
        summary = admin_service.dashboard_summary()
    assert summary["users"] == 5
    assert summary["pendingTotal"] == 1


def test_export_openapi_generates_valid_json_and_ts_contracts(tmp_path: Path):
    openapi_out = tmp_path / "openapi.json"
    ts_out = tmp_path / "api-generated.d.ts"
    res = export_contracts(openapi_out=openapi_out, ts_out=ts_out)
    assert res["pathCount"] > 100
    assert res["schemaCount"] > 20
    spec = json.loads(openapi_out.read_text(encoding="utf-8"))
    assert "/api/health/live" in spec["paths"]
    ts_text = ts_out.read_text(encoding="utf-8")
    assert "export interface ApiEndpoints" in ts_text
    assert '"/api/health/live"' in ts_text
