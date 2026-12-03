"""Release regressions through the real authentication API and PostgreSQL."""

import hashlib
import uuid

import pytest
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from app import app
from core.password import hash_password
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db

API = "/api/tech-transfer/v1"
VERIFY = f"{API}/me/security/step-up/verify"
PASSWORD = "P4R3-test-only-password!"
ROLE_UPDATE = {"permissions": ["audit.read"], "name": "P4R3 audit role"}


@pytest.fixture
def authenticated_admin(migrated_db, monkeypatch):
    username = f"p4r3_{uuid.uuid4().hex[:12]}"
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            "INSERT INTO app_user (id, user_no) VALUES (%s, %s) RETURNING id",
            (int(uuid.uuid4().hex[:12], 16), username),
        )
        user_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO user_credential (user_id, username, password_hash, password_configured) VALUES (%s,%s,%s,TRUE)",
            (user_id, username, hash_password(PASSWORD)),
        )
        cur.execute(
            "INSERT INTO admin_user_role (user_id, role_code, data_scope, status) "
            "VALUES (%s, 'super_admin', 'all', 'active')",
            (user_id,),
        )
    # connection.dsn 会脱敏密码；用真实 DSN 拼出临时库名建池。
    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        # Avoid sharing the production per-IP login bucket with unrelated tests.
        test_peer = f"2001:db8:{user_id >> 32:x}:{(user_id >> 16) & 0xFFFF:x}:{user_id & 0xFFFF:x}::1"
        with TestClient(app, client=(test_peer, 41000)) as client:
            login = client.post(f"{API}/auth/login", json={"username": username, "password": PASSWORD})
            assert login.status_code == 200, login.text
            client.headers["Authorization"] = f"Bearer {login.json()['data']['accessToken']}"
            yield client
    finally:
        if not pool.closed:
            pool.closeall()


def _verify(client, **fields):
    return client.post(
        VERIFY,
        json={
            "purpose": "admin_role_update",
            "method": "password",
            "currentPassword": PASSWORD,
            "targetResource": "auditor",
            "operation": ROLE_UPDATE,
            **fields,
        },
    )


def _prepare(client, purpose, target, payload):
    response = client.post(
        f"{API}/me/security/step-up/prepare",
        json={"purpose": purpose, "targetResource": str(target), "operation": payload},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.parametrize("fields", [{}, {"requestDigest": None}, {"requestDigest": " "}, {"requestDigest": "invalid"}])
def test_required_digest_rejected_at_real_auth_api(authenticated_admin, fields):
    assert _verify(authenticated_admin, **fields).status_code == 400


def test_legacy_unbound_grant_rejected_by_role_write(authenticated_admin, migrated_db):
    payload = ROLE_UPDATE
    digest = _prepare(authenticated_admin, "admin_role_update", "auditor", payload)["requestDigest"]
    response = _verify(authenticated_admin, requestDigest=digest)
    assert response.status_code == 200, response.text
    grant = response.json()["data"]["stepUpGrant"]
    grant_hash = hashlib.sha256(grant.encode()).hexdigest()
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("UPDATE step_up_grant SET request_digest = NULL WHERE grant_hash = %s", (grant_hash,))
        assert cur.rowcount == 1

    response = authenticated_admin.patch(
        f"{API}/admin/system/roles/auditor", json=payload, headers={"X-Step-Up-Grant": grant}
    )
    assert response.status_code == 403


def test_org_operator_cannot_access_platform_institutions_or_totals(authenticated_admin, migrated_db):
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code = 'super_admin'")
        user_id = cur.fetchone()[0]
        cur.execute(
            "UPDATE admin_user_role SET role_code = 'platform_operator', data_scope = 'org' WHERE user_id = %s",
            (user_id,),
        )
        cur.execute(
            "INSERT INTO institution (kind, name) VALUES ('platform', 'Org A'), ('platform', 'Org B') RETURNING id"
        )
        org_a, org_b = [row[0] for row in cur.fetchall()]
        cur.execute(
            "INSERT INTO organization_membership (org_id, user_id, role) VALUES (%s, %s, 'admin')", (org_a, user_id)
        )

    client = authenticated_admin
    for path in ("institutions", f"institutions/{org_b}", "dashboard/summary"):
        assert client.get(f"{API}/admin/{path}").status_code == 403, path
    assert client.patch(f"{API}/admin/institutions/{org_b}", json={"name": "Changed"}).status_code == 403
    assert client.delete(f"{API}/admin/institutions/{org_b}").status_code == 403
    for action in ("online", "offline"):
        assert client.post(f"{API}/admin/institutions/{org_b}/{action}").status_code == 403
    assert client.post(f"{API}/admin/institutions/import", json={"items": [{"name": "Org B"}]}).status_code == 403
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT name, status FROM institution WHERE id = %s", (org_b,))
        assert cur.fetchone() == ("Org B", "active")


def test_explicit_self_scope_does_not_inherit_org_membership():
    from core.resource_scope import resolve_resource_scope

    scope = resolve_resource_scope({"userId": 4, "dataScope": "self", "organizationIds": [101]})
    assert scope.data_scope == "self"
    assert not scope.organization_ids


def test_strategy_publish_binds_live_draft_params(authenticated_admin):
    client = authenticated_admin
    path = f"{API}/admin/ai/strategies"
    response = client.post(path, json={"name": "Release draft", "params": {"defaultTopK": 3}})
    assert response.status_code == 201, response.text
    draft = response.json()["data"]
    response = client.get(path)
    assert response.status_code == 200
    active = next((s["versionNo"] for s in response.json()["data"]["list"] if s["status"] == "published"), "")

    def publish(current, change_after_grant=False):
        payload = {"expectedActiveVersion": active, "paramsHash": current["paramsHash"]}
        digest = _prepare(client, "admin_ai_strategy_publish", current["id"], payload)["requestDigest"]
        verify = client.post(
            VERIFY,
            json={
                "purpose": "admin_ai_strategy_publish",
                "method": "password",
                "currentPassword": PASSWORD,
                "targetResource": str(current["id"]),
                "requestDigest": digest,
                "operation": payload,
            },
        )
        assert verify.status_code == 200, verify.text
        if change_after_grant:
            changed = client.patch(f"{path}/{draft['id']}", json={"params": {"defaultTopK": 4}})
            assert changed.status_code == 200, changed.text
        return client.post(
            f"{path}/{current['id']}/publish",
            json=payload,
            headers={"X-Step-Up-Grant": verify.json()["data"]["stepUpGrant"]},
        )

    assert publish(draft, change_after_grant=True).status_code == 403
    current = next(s for s in client.get(path).json()["data"]["list"] if s["id"] == draft["id"])
    assert current["status"] == "draft"
    assert current["paramsHash"] != draft["paramsHash"]
    published = publish(current)
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "published"


def test_card_attribution_checks_both_impression_routes(authenticated_admin, migrated_db, monkeypatch):
    from psycopg2.extras import Json

    from config import settings

    monkeypatch.setattr(settings, "AI_FEATURE_ENABLED", True)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code = 'super_admin'")
        user_id = cur.fetchone()[0]
        for ref, status, cards in (
            ("empty", "succeeded", []),
            ("failed", "failed", [{"id": 77, "card_type": "achievement"}]),
            ("untyped", "succeeded", [{"id": 77}]),
            ("valid", "succeeded", [{"id": 77, "card_type": "achievement"}]),
        ):
            cur.execute(
                "INSERT INTO ai_chat_turn (user_id, turn_id, recommendation_id, user_message, status, cards) "
                "VALUES (%s, %s, %s, 'fixture', %s, %s)",
                (user_id, ref, f"rec-{ref}", status, Json(cards)),
            )
    client = authenticated_admin
    payload = {"targetType": "achievement", "targetId": 77}
    for ref in ("empty", "failed", "untyped", "valid"):
        expected = 200 if ref == "valid" else 400
        for path in ("cards/click", "cards/impression", f"recommendations/{ref}/impressions"):
            response = client.post(f"{API}/ai/{path}", json={**payload, "recommendationId": f"rec-{ref}"})
            assert response.status_code == expected, (path, ref, response.text)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT recommendation_id, target_type, target_id FROM ai_recommendation_impression")
        assert cur.fetchall() == [("rec-valid", "achievement", 77)]


def test_funnel_requires_same_card_and_in_window_predecessors(authenticated_admin, migrated_db):
    from modules.recommendation_ops.ops_service import get_ai_funnel

    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code = 'super_admin'")
        user_id = cur.fetchone()[0]
        for ref, age in (("strict", 1), ("different-card", 1), ("late", 5), ("historical", 30)):
            cur.execute(
                """INSERT INTO ai_chat_turn (user_id, turn_id, recommendation_id, user_message, status, cards,
                                             created_at, completed_at)
                   VALUES (%s, %s, %s, 'fixture', 'succeeded',
                     '[{"id":77,"card_type":"achievement"},{"id":78,"card_type":"achievement"}]',
                     NOW() - make_interval(days => %s), NOW() - make_interval(days => %s))""",
                (user_id, ref, ref, age, age),
            )
            cur.execute(
                """INSERT INTO ai_recommendation_impression
                    (recommendation_id,user_id,target_type,target_id,created_at)
                   VALUES (%s,%s,'achievement',77,NOW() - INTERVAL '1 hour')""",
                (ref, user_id),
            )
            cur.execute(
                """INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata)
                   VALUES ('ai_result_clicked', %s, 'achievement', %s,
                     jsonb_build_object('recommendationId', %s::text, 'source', 'api'))""",
                (user_id, 78 if ref == "different-card" else 77, ref),
            )
    funnel = get_ai_funnel(7, attribution_window_days=2)
    stages = {stage["key"]: stage["count"] for stage in funnel["stages"]}
    assert stages == {
        "requested": 3,
        "completed": 3,
        "with_results": 3,
        "impression": 2,
        "clicked": 1,
        "cooperation": 0,
    }
    assert funnel["rawCounts"]["clicks"] == 2


def _issue(client, purpose, preview, operation):
    response = client.post(
        VERIFY,
        json={
            "purpose": purpose,
            "method": "password",
            "currentPassword": PASSWORD,
            "targetResource": preview["targetResource"],
            "requestDigest": preview["requestDigest"],
            "operation": operation,
        },
    )
    assert response.status_code == 200, response.text
    return {"X-Step-Up-Grant": response.json()["data"]["stepUpGrant"]}


def test_admin_grant_canonicalizes_user_number_and_binds_role(authenticated_admin, migrated_db):
    client = authenticated_admin
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (user_no) VALUES ('TARGET-P4R3') RETURNING id")
        target_id = cur.fetchone()[0]

    payload = {"userNoOrId": "TARGET-P4R3", "roleCode": "auditor", "dataScope": "all", "reason": "fixture"}
    preview = _prepare(client, "admin_grant", "TARGET-P4R3", payload)
    assert preview == _prepare(client, "admin_grant", target_id, payload)
    assert preview["targetResource"] == str(target_id)
    grant = _issue(client, "admin_grant", preview, payload)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("UPDATE admin_role SET permissions = '[\"audit.read\"]' WHERE code = 'auditor'")
    path = f"{API}/admin/system/administrators"
    assert client.post(path, json=payload, headers=grant).status_code == 403
    current = _prepare(client, "admin_grant", "TARGET-P4R3", payload)
    grant = _issue(client, "admin_grant", current, payload)
    assert client.post(path, json={**payload, "dataScope": "self"}, headers=grant).status_code == 403
    created = client.post(path, json=payload, headers=grant)
    assert created.status_code == 201, created.text
    assert created.json()["data"]["userId"] == target_id


def test_config_grant_becomes_invalid_after_draft_update(authenticated_admin):
    client = authenticated_admin
    base = f"{API}/admin/system/config/drafts"
    created = client.post(base, json={"configData": {"enableAiEvaluation": True}})
    assert created.status_code == 200 or created.status_code == 201, created.text
    target = created.json()["data"]["id"]
    preview = _prepare(client, "admin_config_publish", target, {})
    grant = _issue(client, "admin_config_publish", preview, {})
    modified = client.patch(f"{base}/{target}", json={"configData": {"enableAiEvaluation": False}})
    assert modified.status_code == 200, modified.text
    assert client.post(f"{base}/{target}/publish", json={}, headers=grant).status_code == 403


def test_taxonomy_grant_becomes_invalid_after_draft_update(authenticated_admin):
    client = authenticated_admin
    base = f"{API}/admin/ai/taxonomy"
    created = client.post(base, json={"standardTerm": "P4R3 test vocabulary"})
    assert created.status_code == 201, created.text
    preview = _prepare(client, "admin_ai_taxonomy_publish", "taxonomy", {})
    grant = _issue(client, "admin_ai_taxonomy_publish", preview, {})
    updated = client.patch(f"{base}/{created.json()['data']['id']}", json={"synonyms": "test synonym"})
    assert updated.status_code == 200, updated.text
    assert (
        client.post(
            f"{base}/publish", json={"contentHash": preview["context"]["contentHash"]}, headers=grant
        ).status_code
        == 403
    )


def test_capital_gate_fails_closed_when_live_config_is_unreadable(authenticated_admin, migrated_db, monkeypatch):
    from core import platform_config

    monkeypatch.setattr(platform_config, "_LAST_TRUSTED_CFG", None)
    assert authenticated_admin.get("/api/invest-orgs").status_code == 200
    assert platform_config._LAST_TRUSTED_CFG["config"]["enableCapitalService"] is True
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("UPDATE platform_config_version SET status = 'retired' WHERE status = 'published'")
        cur.execute(
            "INSERT INTO platform_config_version (version_no,status,config_data) "
            "VALUES ('closed-for-test','published','{\"enableCapitalService\":false}')"
        )
        cur.execute("ALTER TABLE platform_config_version RENAME TO unavailable_test_config")
    assert authenticated_admin.get("/api/invest-orgs").status_code == 503
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("ALTER TABLE unavailable_test_config RENAME TO platform_config_version")
    assert authenticated_admin.get("/api/invest-orgs").status_code == 403


def test_concurrent_role_update_consumes_grant_once(authenticated_admin, migrated_db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    client = authenticated_admin
    preview = _prepare(client, "admin_role_update", "auditor", ROLE_UPDATE)
    grant = _issue(client, "admin_role_update", preview, ROLE_UPDATE)
    start = Barrier(2)

    def save():
        start.wait(timeout=10)
        return client.patch(f"{API}/admin/system/roles/auditor", json=ROLE_UPDATE, headers=grant).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(lambda _: save(), range(2))) == [200, 403]
    with migrated_db.cursor() as cur:
        cur.execute("SELECT status FROM step_up_grant WHERE purpose = 'admin_role_update'")
        assert cur.fetchall() == [("consumed",)]
