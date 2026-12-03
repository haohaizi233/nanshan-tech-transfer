"""Phase P4-R Batch D 测试：阶段轨迹追加、点击归属校验、反馈修订历史与合作归因漏斗。"""

from __future__ import annotations

from contextlib import contextmanager

from fastapi.testclient import TestClient

from app import app
from core.middleware import identity


def test_ai_card_click_validates_ownership_and_card_membership(monkeypatch):
    from routes import ai as ai_route

    recorded = []

    class _Cur:
        def __init__(self, row):
            self.row = row

        def execute(self, sql, params=()):
            pass

        def fetchall(self):
            return [self.row] if self.row else []

    @contextmanager
    def fake_cur_none():
        yield _Cur(None)

    @contextmanager
    def fake_cur_valid():
        yield _Cur(
            {
                "id": 10,
                "recommendation_id": "rec-10",
                "turn_id": "my-turn",
                "status": "succeeded",
                "cards": [{"id": 55, "card_type": "achievement"}],
            }
        )

    app.dependency_overrides[identity] = lambda: {"userId": 7, "userNo": "U7", "roles": ["user"]}
    try:
        client = TestClient(app)

        # 1. Non-existent or other user's turnId -> 404
        monkeypatch.setattr("db.get_cursor", fake_cur_none)
        r1 = client.post(
            "/api/tech-transfer/v1/ai/cards/click",
            json={"targetType": "achievement", "targetId": 55, "turnId": "other-turn", "position": 1},
        )
        assert r1.status_code == 404

        # 2. Target card not in recommendation cards -> 400
        monkeypatch.setattr("db.get_cursor", fake_cur_valid)
        r2 = client.post(
            "/api/tech-transfer/v1/ai/cards/click",
            json={"targetType": "achievement", "targetId": 999, "turnId": "my-turn", "position": 1},
        )
        assert r2.status_code == 400

        # 3. Valid click records recommendationId
        monkeypatch.setattr(
            "modules.analytics.service.record_product_event",
            lambda *a, **kw: recorded.append(kw.get("metadata")),
        )
        r3 = client.post(
            "/api/tech-transfer/v1/ai/cards/click",
            json={"targetType": "achievement", "targetId": 55, "turnId": "my-turn", "position": 1},
        )
        assert r3.status_code == 200
        assert r3.json()["data"]["recommendationId"] == "rec-10"
        assert recorded and recorded[0]["recommendationId"] == "rec-10"
    finally:
        app.dependency_overrides.pop(identity, None)
        _ = ai_route


def test_ai_funnel_includes_cooperation_stage_and_degraded_status(monkeypatch):
    from modules.recommendation_ops import ops_service

    @contextmanager
    def err_cur():
        raise RuntimeError("db err")
        yield

    monkeypatch.setattr(ops_service, "get_cursor", err_cur)
    res = ops_service.get_ai_funnel(days=7)
    assert res["dataStatus"] == "degraded"
    assert res["stages"][-1]["key"] == "cooperation"
