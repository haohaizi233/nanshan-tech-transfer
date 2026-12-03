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
