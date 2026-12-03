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
from core.step_up_policy import compute_admin_request_digest
from tests.test_migrations_fresh_replay import fresh_db, migrated_db  # noqa: F401

API = "/api/tech-transfer/v1"
VERIFY = f"{API}/me/security/step-up/verify"
PASSWORD = "P4R3-test-only-password!"


@pytest.fixture
def authenticated_admin(migrated_db, monkeypatch):
    username = f"p4r3_{uuid.uuid4().hex[:12]}"
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (user_no) VALUES (%s) RETURNING id", (username,))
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
    pool = ThreadedConnectionPool(1, 4, migrated_db.dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        with TestClient(app) as client:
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
            **fields,
        },
    )


@pytest.mark.parametrize("fields", [{}, {"requestDigest": None}, {"requestDigest": " "}, {"requestDigest": "invalid"}])
def test_required_digest_rejected_at_real_auth_api(authenticated_admin, fields):
    assert _verify(authenticated_admin, **fields).status_code == 400


def test_legacy_unbound_grant_rejected_by_role_write(authenticated_admin, migrated_db):
    payload = {"permissions": ["audit.read"], "name": "P4R3 audit role"}
    digest = compute_admin_request_digest("admin_role_update", payload)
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
