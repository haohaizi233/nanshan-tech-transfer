"""Exercise the recommendation and cooperation HTTP chain against PostgreSQL."""

from psycopg2.extras import Json

from config import settings
from tests.test_phase_p4_r3_release_postgres import API
from tests.test_phase_p4_r3_release_postgres import authenticated_admin as authenticated_admin
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


def test_recommendation_card_to_cooperation_funnel(authenticated_admin, migrated_db, monkeypatch):
    monkeypatch.setattr(settings, "AI_FEATURE_ENABLED", True)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code='super_admin'")
        actor = cur.fetchone()[0]
        cur.execute("INSERT INTO app_user(id, user_no) VALUES (992, 'P4R4-OWNER')")
        cur.execute(
            """INSERT INTO achievement (owner_user_id, created_by_user_id, title, tech_intro, status, published_at)
               VALUES (992, 992, 'p4r4-card', 'fixture', 'published', NOW()),
                      (992, 992, 'p4r4-direct', 'fixture', 'published', NOW()) RETURNING id"""
        )
        card_id, direct_id = (row[0] for row in cur.fetchall())
        cur.execute(
            """INSERT INTO ai_chat_turn (user_id, turn_id, recommendation_id, user_message, status, cards, completed_at)
               VALUES (%s, 'p4r4-turn', 'p4r4-rec', 'fixture', 'succeeded', %s, NOW())""",
            (actor, Json([{"id": card_id, "card_type": "achievement"}])),
        )

    client = authenticated_admin
    card = {"targetType": "achievement", "targetId": card_id, "recommendationId": "p4r4-rec"}
    for event in ("impression", "impression", "click"):
        response = client.post(f"{API}/ai/cards/{event}", json=card)
        assert response.status_code == 200, response.text
    for target, key in ((card, "card"), ({**card, "targetId": direct_id}, "direct")):
        response = client.post(
            f"{API}/cooperations",
            json={**target, "contactShareConsent": True},
            headers={"Idempotency-Key": f"p4r4-cooperation-{key}"},
        )
        assert response.status_code == 201, response.text

    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT recommendation_id, result_type, result_id, user_id FROM ai_cooperation_attribution")
        assert cur.fetchall() == [("p4r4-rec", "achievement", card_id, actor)]
        cur.execute("SELECT COUNT(*) FROM ai_recommendation_impression")
        assert cur.fetchone() == (1,)
        cur.execute("SELECT COUNT(*) FROM cooperation_intent")
        assert cur.fetchone() == (2,)
    funnel = client.get(f"{API}/admin/ai/funnel")
    assert funnel.status_code == 200, funnel.text
    stages = {stage["key"]: stage["count"] for stage in funnel.json()["data"]["stages"]}
    assert (stages["impression"], stages["clicked"], stages["cooperation"]) == (1, 1, 1)
