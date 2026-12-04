"""P5-A / A06：RBAC 正向/资源范围矩阵、撤权旧 Token 与 Redis 失联恢复门禁测试。"""

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import jwt
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings
from core.errors import BizError
from core.file_token import generate_file_token
from modules.file.service import get_uploaded_file
from modules.security.rate_limiter import SecurityRateLimiter


def _make_access_token(user_id: int, *, roles=None, ver: int = 1) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "userNo": f"U{user_id:03d}",
        "roles": roles or ["user"],
        "ver": ver,
        "type": "access",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


class TestA06ReleaseGateMatrix:
    def test_rbac_positive_allow_and_non_admin_deny(self):
        from app import app
        from core.rbac_enforcer import AuthorizationContext

        def _ctx(uid: int):
            if uid == 1:
                return AuthorizationContext(
                    user_id=1,
                    role_code="super_admin",
                    permissions=frozenset({"*"}),
                    data_scope="all",
                    organization_ids=(),
                    is_super_admin=True,
                )
            return AuthorizationContext(
                user_id=uid,
                role_code="user",
                permissions=frozenset(),
                data_scope="self",
                organization_ids=(),
                is_super_admin=False,
            )

        with (
            patch("db.init_pool"),
            patch("db.close_pool"),
            patch("core.middleware._user_is_active", return_value=True),
            patch("core.middleware._user_session_version", return_value=1),
            patch("core.rbac_enforcer.resolve_authorization_context", side_effect=lambda uid, cur=None: _ctx(uid)),
            patch("routes.admin.list_achievements_admin", return_value={"items": [], "total": 0}),
        ):
            with TestClient(app) as client:
                admin_tok = _make_access_token(1, roles=["admin"])
                user_tok = _make_access_token(2, roles=["user"])
                assert (
                    client.get(
                        "/api/tech-transfer/v1/admin/achievements",
                        headers={"Authorization": f"Bearer {admin_tok}"},
                    ).status_code
                    == 200
                )
                assert (
                    client.get(
                        "/api/tech-transfer/v1/admin/achievements",
                        headers={"Authorization": f"Bearer {user_tok}"},
                    ).status_code
                    == 403
                )

    def test_resource_scope_owner_and_org_admin_vs_cross_org(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
        obj = tmp_path / "10" / "secret.png"
        obj.parent.mkdir(parents=True, exist_ok=True)
        obj.write_bytes(b"\x89PNG\r\n\x1a\n")

        def _make_cursor(org_allowed: bool):
            class _Cur:
                def __init__(self):
                    self._calls = 0

                def execute(self, sql, params=()):
                    self._calls += 1

                def fetchone(self):
                    if self._calls == 1:
                        return {
                            "id": 99,
                            "storage_key": "10/secret.png",
                            "original_name": "secret.png",
                            "mime_type": "image/png",
                            "created_by": 10,
                        }
                    return {"ok": 1} if org_allowed else None

            cur = _Cur()
            return type("_CM", (), {"__enter__": lambda s: cur, "__exit__": lambda s, *a: False})()

        # Owner (user 10) allowed
        with patch("modules.file.service.get_cursor", return_value=_make_cursor(False)):
            p, _mime, _name = get_uploaded_file(99, 10)
            assert p.name == "secret.png"

        # Same-org admin (user 20) allowed
        with patch("modules.file.service.get_cursor", return_value=_make_cursor(True)):
            _p, _mime, name = get_uploaded_file(99, 20)
            assert name == "secret.png"

        # Cross-org / unrelated user (user 30) denied
        with patch("modules.file.service.get_cursor", return_value=_make_cursor(False)):
            with pytest.raises(BizError) as exc:
                get_uploaded_file(99, 30)
            assert exc.value.http_status == 403

    def test_old_tokens_rejected_after_session_revocation(self):
        from app import app

        with (
            patch("db.init_pool"),
            patch("db.close_pool"),
            patch("core.middleware._user_is_active", return_value=True),
            patch("core.middleware._user_session_version", return_value=2),
        ):
            with TestClient(app) as client:
                stale_ver1 = _make_access_token(1, ver=1)
                resp = client.get("/api/tech-transfer/v1/files/1", headers={"Authorization": f"Bearer {stale_ver1}"})
                assert resp.status_code == 401

        with (
            patch("db.init_pool"),
            patch("db.close_pool"),
            patch("core.middleware._user_is_active", return_value=False),
            patch("routes.file._can_review_import_media", return_value=False),
            patch("routes.file.get_uploaded_file", side_effect=BizError("TT_COMMON_40301", "无权访问此文件", 403)),
        ):
            with TestClient(app) as client:
                ftok = generate_file_token(42, 1, ttl_seconds=300)
                resp = client.get(f"/api/tech-transfer/v1/files/1?file_token={ftok}")
                assert resp.status_code == 403

    def test_redis_outage_fails_closed_in_prod_and_recovers(self, monkeypatch):
        monkeypatch.setattr(settings, "REDIS_ENABLED", True)
        monkeypatch.setattr(settings, "APP_ENV", "production")

        fake_client = MagicMock()
        fake_client.script_load.return_value = "sha-ok"
        fake_client.evalsha.side_effect = ConnectionError("redis down")

        limiter = SecurityRateLimiter.__new__(SecurityRateLimiter)
        limiter._redis_client = fake_client
        limiter._lua_sha = "sha-ok"

        # Redis outage in production fails closed (503) and resets handle for recovery
        with pytest.raises(BizError) as exc:
            limiter.check("k:outage", limit=5, window_s=60)
        assert exc.value.http_status == 503
        assert limiter._redis_client is None

        # Recovery: Redis comes back and allows within limit
        fake_client.evalsha.side_effect = None
        fake_client.evalsha.return_value = 1
        with patch("modules.security.rate_limiter.redis.Redis.from_url", return_value=fake_client):
            limiter.check("k:outage", limit=5, window_s=60)
        assert limiter._redis_client is fake_client
