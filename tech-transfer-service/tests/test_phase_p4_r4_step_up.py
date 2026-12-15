"""Real JWT and PostgreSQL regression for Step-up lifetime and actor binding."""

from core.password import hash_password
from tests.test_phase_p4_r3_release_postgres import API, PASSWORD, ROLE_UPDATE, _issue, _prepare
from tests.test_phase_p4_r3_release_postgres import authenticated_admin as authenticated_admin
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


def test_role_grant_cannot_be_taken_by_another_admin_or_used_after_expiry(authenticated_admin, migrated_db):
    purpose = "admin_role_update"
    path = f"{API}/admin/system/roles/auditor"
    client = authenticated_admin
    preview = _prepare(client, purpose, "auditor", ROLE_UPDATE)
    grant = _issue(client, purpose, preview, ROLE_UPDATE)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT name FROM admin_role WHERE code='auditor'")
        original = cur.fetchone()[0]
        cur.execute("INSERT INTO app_user (user_no) VALUES ('r4-other-admin') RETURNING id")
        other_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO user_credential(user_id,username,password_hash,password_configured) VALUES (%s,%s,%s,TRUE)",
            (other_id, "r4-other-admin", hash_password(PASSWORD)),
        )
        cur.execute(
            "INSERT INTO admin_user_role(user_id,role_code,data_scope) VALUES (%s,'super_admin','all')", (other_id,)
        )
    login = client.post(f"{API}/auth/login", json={"username": "r4-other-admin", "password": PASSWORD})
    assert login.status_code == 200
    other = {"Authorization": f"Bearer {login.json()['data']['accessToken']}", **grant}
    assert client.patch(path, json=ROLE_UPDATE, headers=other).status_code == 403
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("UPDATE step_up_grant SET expires_at=NOW() - interval '1 second' WHERE purpose=%s", (purpose,))
        assert cur.rowcount == 1
    assert client.patch(path, json=ROLE_UPDATE, headers=grant).status_code == 403
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT name FROM admin_role WHERE code='auditor'")
        assert cur.fetchone()[0] == original


def test_step_up_grant_succeeds_after_session_version_bump(authenticated_admin, migrated_db):
    purpose = "admin_role_update"
    path = f"{API}/admin/system/roles/auditor"
    client = authenticated_admin
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM user_credential WHERE username='r4-admin'")
        row = cur.fetchone()
        if row:
            admin_id = row[0]
        else:
            cur.execute("SELECT user_id FROM admin_user_role ORDER BY user_id LIMIT 1")
            admin_id = cur.fetchone()[0]
        cur.execute("UPDATE app_user SET session_version=2 WHERE id=%s", (admin_id,))
        cur.execute("SELECT username FROM user_credential WHERE user_id=%s", (admin_id,))
        username = cur.fetchone()[0]
    old_grant = client.headers.copy()
    login = client.post(f"{API}/auth/login", json={"username": username, "password": PASSWORD})
    assert login.status_code == 200
    fresh_headers = {"Authorization": f"Bearer {login.json()['data']['accessToken']}"}
    client.headers.clear()
    client.headers.update(fresh_headers)
    preview = _prepare(client, purpose, "auditor", ROLE_UPDATE)
    grant = _issue(client, purpose, preview, ROLE_UPDATE)
    # Old token (session_version=1) must still be rejected even with the new grant
    assert client.patch(path, json=ROLE_UPDATE, headers={**old_grant, **grant}).status_code in (401, 403)
    # Fresh token (session_version=2) must succeed
    assert client.patch(path, json=ROLE_UPDATE, headers=grant).status_code == 200
