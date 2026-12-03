"""Exercise the recommendation and cooperation HTTP chain against PostgreSQL."""

import pytest
from psycopg2.extras import Json

from config import settings
from tests.test_phase_p4_r3_release_postgres import API
from tests.test_phase_p4_r3_release_postgres import authenticated_admin as authenticated_admin
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


@pytest.mark.parametrize("target_type", ["achievement", "demand"])
def test_recommendation_card_to_cooperation_funnel(authenticated_admin, migrated_db, monkeypatch, target_type):
    monkeypatch.setattr(settings, "AI_FEATURE_ENABLED", True)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code='super_admin'")
        actor = cur.fetchone()[0]
        cur.execute("INSERT INTO app_user(id, user_no) VALUES (992, 'P4R4-OWNER')")
        if target_type == "achievement":
            cur.execute(
                """INSERT INTO achievement (owner_user_id, created_by_user_id, title, tech_intro, status, published_at)
                   VALUES (992, 992, 'p4r4-card', 'fixture', 'published', NOW()),
                          (992, 992, 'p4r4-direct', 'fixture', 'published', NOW()) RETURNING id"""
            )
        else:
            cur.execute(
                """INSERT INTO demand (owner_user_id, created_by_user_id, title, description, status, published_at)
                   VALUES (992, 992, 'p4r4-card', 'fixture', 'published', NOW()),
                          (992, 992, 'p4r4-direct', 'fixture', 'published', NOW()) RETURNING id"""
            )
        card_id, direct_id = (row[0] for row in cur.fetchall())
        cur.execute(
            """INSERT INTO ai_chat_turn (user_id, turn_id, recommendation_id, user_message, status, cards, completed_at)
               VALUES (%s, 'p4r4-turn', 'p4r4-rec', 'fixture', 'succeeded', %s, NOW())""",
            (actor, Json([{"id": card_id, "card_type": target_type}])),
        )

    client = authenticated_admin
    card = {"targetType": target_type, "targetId": card_id, "recommendationId": "p4r4-rec"}
    for event in ("impression", "impression", "click"):
        response = client.post(f"{API}/ai/cards/{event}", json=card)
        assert response.status_code == 200, response.text
    cooperation_path = f"{API}/cooperations"
    body = {**card, "contactShareConsent": True}
    headers = {"X-Idempotency-Key": f"p4r4-cooperation-{actor}"}
    response = client.post(cooperation_path, json=body, headers=headers)
    assert response.status_code == 201, response.text
    replay = client.post(cooperation_path, json=body, headers=headers)
    assert replay.status_code == 201 and replay.headers.get("Idempotent-Replay") == "true"
    assert replay.json()["data"]["id"] == response.json()["data"]["id"]
    assert client.post(cooperation_path, json=body).status_code == 409
    direct = client.post(cooperation_path, json={**body, "targetId": direct_id})
    assert direct.status_code == 201, direct.text

    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT recommendation_id, result_type, result_id, user_id FROM ai_cooperation_attribution")
        assert cur.fetchall() == [("p4r4-rec", target_type, card_id, actor)]
        cur.execute("SELECT COUNT(*) FROM ai_recommendation_impression")
        assert cur.fetchone() == (1,)
        cur.execute("SELECT COUNT(*) FROM cooperation_intent")
        assert cur.fetchone() == (2,)
    funnel = client.get(f"{API}/admin/ai/funnel")
    assert funnel.status_code == 200, funnel.text
    stages = {stage["key"]: stage["count"] for stage in funnel.json()["data"]["stages"]}
    assert (stages["impression"], stages["clicked"], stages["cooperation"]) == (1, 1, 1)


def test_invalid_and_out_of_window_cooperation_references(authenticated_admin, migrated_db, monkeypatch):
    monkeypatch.setattr(settings, "AI_FEATURE_ENABLED", True)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code='super_admin'")
        actor = cur.fetchone()[0]
        cur.execute("INSERT INTO app_user(id, user_no) VALUES (992, 'P4R4-OWNER')")
        cur.execute(
            """INSERT INTO achievement (owner_user_id, created_by_user_id, title, tech_intro, status, published_at)
               SELECT 992, 992, 'p4r4-target-' || n, 'fixture', 'published', NOW()
               FROM generate_series(1, 7) n RETURNING id"""
        )
        natural, empty, failed, foreign, clicked, other, late = (row[0] for row in cur.fetchall())
        for reference, owner, status, ids, age in (
            ("empty", actor, "succeeded", [], 0),
            ("failed", actor, "failed", [failed], 0),
            ("foreign", 992, "succeeded", [foreign], 0),
            ("different-card", actor, "succeeded", [clicked, other], 0),
            ("outside-window", actor, "succeeded", [late], 3),
        ):
            cur.execute(
                """INSERT INTO ai_chat_turn
                     (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at)
                   VALUES (%s, %s, %s, 'fixture', %s, %s, NOW() - make_interval(days => %s),
                           NOW() - make_interval(days => %s))""",
                (
                    owner,
                    reference,
                    reference,
                    status,
                    Json([{"id": i, "card_type": "achievement"} for i in ids]),
                    age,
                    age,
                ),
            )

    client = authenticated_admin
    for reference, target in (("different-card", clicked), ("outside-window", late)):
        attrs = {"targetType": "achievement", "targetId": target, "recommendationId": reference}
        for event in ("impression", "click"):
            response = client.post(f"{API}/ai/cards/{event}", json=attrs)
            assert response.status_code == 200, response.text
    for reference, target in (
        (None, natural),
        ("empty", empty),
        ("failed", failed),
        ("foreign", foreign),
        ("different-card", other),
        ("outside-window", late),
    ):
        response = client.post(
            f"{API}/cooperations",
            json={
                "targetType": "achievement",
                "targetId": target,
                "recommendationId": reference,
                "contactShareConsent": True,
            },
        )
        assert response.status_code == 201, response.text

    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM cooperation_intent")
        assert cur.fetchone() == (6,)
        cur.execute("SELECT recommendation_id, result_id FROM ai_cooperation_attribution ORDER BY recommendation_id")
        assert cur.fetchall() == [("different-card", other), ("outside-window", late)]
    funnel = client.get(f"{API}/admin/ai/funnel", params={"days": 7, "attributionWindowDays": 1})
    assert funnel.status_code == 200, funnel.text
    stages = {stage["key"]: stage["count"] for stage in funnel.json()["data"]["stages"]}
    assert (stages["impression"], stages["clicked"], stages["cooperation"]) == (1, 1, 0)
