"""Phase P4-R2 Batch D: 统一推荐记录、无豁免点击校验、真实曝光幂等与 SAVEPOINT 合作归因测试。"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app
from core.jwt_utils import sign_access_token
from modules.cooperation import service as coop_svc


def _auth(uid=10):
    tok = sign_access_token(uid, f"U{uid:03d}", ["user"], sid="11111111-1111-1111-1111-111111111111", session_version=1)
    return {"Authorization": f"Bearer {tok}"}


def test_d02_d03_d04_d05_click_and_impression_strictly_verified_without_match_bypass(monkeypatch):
    turns = {
        (10, "match-real-1"): {
            "id": 201,
            "recommendation_id": "match-real-1",
            "turn_id": "match-real-1",
            "status": "succeeded",
            "scene": "demand_match",
            "cards": [{"id": 77, "card_type": "achievement"}],
        }
    }
    impressions = set()

    class _Cur:
        def __init__(self):
            self._one = None

        def execute(self, sql, params=()):
            self._one = None
            if "FROM ai_chat_turn" in sql:
                uid, ref1, _ = params
                self._one = turns.get((int(uid), str(ref1)))
            elif "INSERT INTO ai_recommendation_impression" in sql:
                rec_id, uid, ttype, tid, *_ = params
                impressions.add((rec_id, int(uid), ttype, int(tid)))

        def fetchall(self):
            return [self._one] if self._one else []

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr("core.middleware._user_is_active", lambda uid: True)
    monkeypatch.setattr("core.middleware._user_session_version", lambda uid: 1)
    monkeypatch.setattr("core.middleware._session_is_active", lambda uid, sid: True)
    monkeypatch.setattr("db.get_cursor", fake_cur)
    monkeypatch.setattr("modules.analytics.service.record_product_event", lambda *a, **kw: None)

    client = TestClient(app)

    # D04: forged match-* ID is REJECTED (404), no special bypass!
    r_forged = client.post(
        "/api/tech-transfer/v1/ai/cards/click",
        headers=_auth(10),
        json={"turnId": "match-forged-999", "targetType": "achievement", "targetId": 77, "position": 1},
    )
    assert r_forged.status_code == 404

    # D02: cross-user access to real match-real-1 is REJECTED (404)
    r_other = client.post(
        "/api/tech-transfer/v1/ai/cards/click",
        headers=_auth(99),
        json={"turnId": "match-real-1", "targetType": "achievement", "targetId": 77, "position": 1},
    )
    assert r_other.status_code == 404

    # D05: target card not in recommendation cards is REJECTED (400)
    r_bad_card = client.post(
        "/api/tech-transfer/v1/ai/cards/click",
        headers=_auth(10),
        json={"turnId": "match-real-1", "targetType": "achievement", "targetId": 888, "position": 1},
    )
    assert r_bad_card.status_code == 400

    # Valid click succeeds
    r_ok = client.post(
        "/api/tech-transfer/v1/ai/cards/click",
        headers=_auth(10),
        json={"turnId": "match-real-1", "targetType": "achievement", "targetId": 77, "position": 1},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"]["recommendationId"] == "match-real-1"

    # D06/D07: real impression is idempotent & rejects unowned/unrelated targets
    r_imp_bad = client.post(
        "/api/tech-transfer/v1/ai/cards/impression",
        headers=_auth(10),
        json={"recommendationId": "match-real-1", "targetType": "achievement", "targetId": 888},
    )
    assert r_imp_bad.status_code == 400

    for _ in range(2):
        r_imp_ok = client.post(
            "/api/tech-transfer/v1/ai/cards/impression",
            headers=_auth(10),
            json={"recommendationId": "match-real-1", "targetType": "achievement", "targetId": 77, "position": 1},
        )
        assert r_imp_ok.status_code == 200
    assert impressions == {("match-real-1", 10, "achievement", 77)}


def test_d09_d12_cooperation_attribution_validates_target_and_uses_savepoint(monkeypatch):
    sql_log = []

    class _CoopCur:
        def __init__(self):
            self._one = None

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            sql_log.append(s)
            self._one = None
            if "FROM achievement" in s:
                self._one = {
                    "id": 55,
                    "title": "AI项目",
                    "status": "published",
                    "owner_user_id": 2,
                    "org_id": 1,
                    "cooperation_remaining": None,
                    "cooperation_policy": "open",
                    "source_org_name": "OrgA",
                }
            elif "SELECT COUNT(*) AS cnt FROM cooperation_intent" in s:
                self._one = {"cnt": 0}
            elif "SELECT id FROM cooperation_intent" in s:
                self._one = None
            elif "FROM user_profile p" in s:
                self._one = {"display_name": "张三", "phone": "13800138000"}
            elif "INSERT INTO cooperation_intent" in s:
                self._one = {"id": 500}
            elif "FROM ai_chat_turn" in s:
                # Target in recommendation is 999, NOT 55 -> unrelated target must NOT attribute!
                self._one = {
                    "recommendation_id": "rec-1",
                    "status": "succeeded",
                    "cards": [{"id": 999, "card_type": "achievement"}],
                }
            elif "INSERT INTO ai_cooperation_attribution" in s:
                raise AssertionError("不相关合作目标禁止写入归因表")

        def fetchone(self):
            return self._one

        def fetchall(self):
            return [self._one] if self._one else []

    @contextmanager
    def fake_cur(commit=False):
        yield _CoopCur()

    monkeypatch.setattr(coop_svc, "get_cursor", fake_cur)
    monkeypatch.setattr(coop_svc, "_insert_event", lambda *a, **kw: None)
    monkeypatch.setattr(coop_svc, "emit_notification", lambda *a, **kw: None)
    monkeypatch.setattr(coop_svc, "audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(coop_svc, "get_intent_detail", lambda iid, uid: {"id": iid, "myRole": "initiator"})

    with patch(
        "modules.system_management.config_service.get_effective_platform_config",
        return_value={"config": {"maxPendingCooperationPerUser": 10}},
    ):
        out = coop_svc.create_intent(
            1,
            "U001",
            {
                "targetType": "achievement",
                "targetId": 55,
                "contactShareConsent": True,
                "recommendationId": "rec-1",
            },
        )
        assert out["id"] == 500
        assert any("SAVEPOINT sp_ai_coop_attr" in s for s in sql_log)
        assert any("RELEASE SAVEPOINT sp_ai_coop_attr" in s for s in sql_log)
