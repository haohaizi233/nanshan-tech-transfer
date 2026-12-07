"""Phase P5-P8-R1 Batch F: OpenAPI JSON 与 TypeScript DTO 契约防漂移测试（F05）。"""

from __future__ import annotations

import json
from pathlib import Path

from tools.export_openapi import check_contracts


def test_openapi_and_ts_contracts_have_zero_drift():
    ok, drifted = check_contracts()
    assert ok, f"OpenAPI/TS contracts drifted: {drifted}. Run `python tech-transfer-service/tools/export_openapi.py`"


def test_openapi_includes_batch_c_and_d_endpoints():
    repo_root = Path(__file__).resolve().parent.parent.parent
    spec = json.loads((repo_root / "docs" / "api" / "openapi.json").read_text(encoding="utf-8"))
    paths = spec.get("paths") or {}
    assert "/api/tech-transfer/v1/admin/transfer-ops/matches/tasks" in paths
    assert "/api/tech-transfer/v1/admin/transfer-ops/notification-preferences" in paths
    assert "/api/tech-transfer/v1/admin/knowledge-graph/build" in paths
    assert "/api/tech-transfer/v1/admin/knowledge-graph/edges/{edge_id}/revoke" in paths
