"""P5-A / A01 媒体 URL 安全与 file_token 授权边界回归测试。"""

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings
from core.errors import forbidden, not_found
from core.file_token import generate_file_token


@pytest.fixture
def client():
    from app import app

    with (
        patch("db.init_pool"),
        patch("db.close_pool"),
        patch("core.middleware._user_session_version", return_value=1),
    ):
        with TestClient(app) as c:
            yield c


def _token(user_id: int = 1) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "userNo": f"U{user_id:03d}",
        "roles": ["user"],
        "type": "access",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _auth(user_id: int = 1) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(user_id)}"}


class TestA01MediaSecurity:
    @patch("core.middleware._user_is_active", return_value=True)
    @patch("routes.file._can_review_import_media", return_value=False)
    @patch("routes.file.get_uploaded_file", side_effect=forbidden("无权访问此文件"))
    def test_create_file_token_denies_unauthorized_user(self, mock_get, mock_rev, mock_active, client):
        resp = client.post("/api/tech-transfer/v1/files/999/token", headers=_auth(user_id=2))
        assert resp.status_code == 403

    @patch("core.middleware._user_is_active", return_value=True)
    @patch("routes.file._can_review_import_media", return_value=False)
    @patch("routes.file.get_uploaded_file", side_effect=not_found("文件不存在"))
    def test_create_file_token_denies_missing_file(self, mock_get, mock_rev, mock_active, client):
        resp = client.post("/api/tech-transfer/v1/files/999/token", headers=_auth(user_id=1))
        assert resp.status_code == 404

    @patch("core.middleware._user_is_active", return_value=False)
    @patch("routes.file._can_review_import_media", return_value=False)
    @patch("routes.file.get_uploaded_file", side_effect=forbidden("无权访问此文件"))
    def test_disabled_user_file_token_rejected(self, mock_get, mock_rev, mock_active, client):
        tok = generate_file_token(user_id=42, file_id=7, ttl_seconds=300)
        resp = client.get(f"/api/tech-transfer/v1/files/7?file_token={tok}")
        assert resp.status_code == 403
        # Disabled user must not be treated as user 42
        assert mock_get.call_args[0][1] is None

    @patch("routes.file._can_review_import_media", return_value=False)
    @patch("routes.file.get_uploaded_file")
    @patch("core.middleware._user_is_active", return_value=True)
    def test_get_uploaded_sets_security_headers(self, mock_active, mock_get, mock_rev, client):
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.write(b"\x89PNG\r\n\x1a\n")
        tmp.close()
        try:
            mock_get.return_value = (Path(tmp.name), "image/png", "demo.png")
            tok = generate_file_token(user_id=1, file_id=5, ttl_seconds=300)
            resp = client.get(f"/api/tech-transfer/v1/files/5?file_token={tok}")
            assert resp.status_code == 200
            assert resp.headers.get("cache-control") == "no-store"
            assert resp.headers.get("x-content-type-options") == "nosniff"
            assert resp.headers.get("referrer-policy") in {"no-referrer", "strict-origin-when-cross-origin"}
        finally:
            os.unlink(tmp.name)

    @patch("core.middleware._user_is_active", return_value=True)
    def test_upload_rejects_svg_active_content(self, mock_active, client):
        resp = client.post(
            "/api/tech-transfer/v1/files",
            headers=_auth(1),
            files={"file": ("evil.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
        )
        assert resp.status_code == 400

    @patch("routes.file._can_review_import_media", return_value=False)
    @patch("routes.file.get_uploaded_file", side_effect=forbidden("无权访问此文件"))
    def test_legacy_query_access_token_can_be_disabled(self, mock_get, mock_rev, client, monkeypatch):
        monkeypatch.setattr(settings, "ALLOW_LEGACY_QUERY_ACCESS_TOKEN", False)
        tok = _token(1)
        resp = client.get(f"/api/tech-transfer/v1/files/5?access_token={tok}")
        assert resp.status_code == 403
        assert mock_get.call_args[0][1] is None
