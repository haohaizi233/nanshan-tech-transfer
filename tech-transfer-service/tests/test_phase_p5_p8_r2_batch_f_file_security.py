"""Phase P5-P8-R2 Batch F tests: scoped v2 file_token, SSRF hardening & legacy token telemetry."""

from __future__ import annotations

import hashlib
import hmac
import time
from io import BytesIO
from unittest.mock import patch

import pytest

from config import settings
from core.file_token import generate_file_token, verify_file_token
from core.observability import MetricsRegistry
from modules.file.service import FileProxyError, _is_forbidden_ip, _SafeRedirectHandler, _validate_proxy_url
from routes.file import _sanitize_download_filename


def test_f01_scoped_v2_file_token_validation_and_legacy_compat():
    tok = generate_file_token(42, 77, ttl_seconds=120, purpose="thumbnail")
    assert tok.startswith("v2:42:77:thumbnail:")
    assert verify_file_token(tok, 77) == 42
    assert verify_file_token(tok, 77, expected_purpose="thumbnail") == 42
    # Purpose mismatch & file_id mismatch rejected
    assert verify_file_token(tok, 77, expected_purpose="download") is None
    assert verify_file_token(tok, 78, expected_purpose="thumbnail") is None
    # Tampered signature rejected
    assert verify_file_token(tok[:-4] + "0000", 77, expected_purpose="thumbnail") is None

    # Expired token rejected
    exp = int(time.time()) - 10
    payload = f"v2:42:77:download:{exp}"
    sig = hmac.new(settings.JWT_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    assert verify_file_token(f"{payload}:{sig}", 77) is None

    # Legacy 4-part token still accepted for default download purpose
    leg_exp = int(time.time()) + 120
    leg_payload = f"42:77:{leg_exp}"
    leg_sig = hmac.new(settings.JWT_SECRET.encode("utf-8"), leg_payload.encode("utf-8"), hashlib.sha256).hexdigest()
    assert verify_file_token(f"{leg_payload}:{leg_sig}", 77) == 42
    assert verify_file_token(f"{leg_payload}:{leg_sig}", 77, expected_purpose="thumbnail") is None


def test_f02_ssrf_blocks_ipv4_mapped_ipv6_metadata_userinfo_ports_and_redirects():
    assert _is_forbidden_ip("127.0.0.1") is True
    assert _is_forbidden_ip("169.254.169.254") is True
    assert _is_forbidden_ip("::ffff:127.0.0.1") is True
    assert _is_forbidden_ip("::ffff:169.254.169.254") is True
    assert _is_forbidden_ip("8.8.8.8") is False

    # Userinfo & non-standard port rejected
    with pytest.raises(FileProxyError):
        _validate_proxy_url(
            "https://user:pass@files.example.com/a.png",
            allowed_hosts={"files.example.com"},
            allow_private=False,
            allow_http=False,
        )
    with patch(
        "modules.file.service.socket.getaddrinfo",
        return_value=[(2, 1, 6, "", ("93.184.216.34", 8443))],
    ):
        with pytest.raises(FileProxyError):
            _validate_proxy_url(
                "https://files.example.com:8443/a.png",
                allowed_hosts={"files.example.com"},
                allow_private=False,
                allow_http=False,
            )

    # DNS resolving to IPv4-mapped IPv6 loopback rejected
    with patch(
        "modules.file.service.socket.getaddrinfo",
        return_value=[(10, 1, 6, "", ("::ffff:127.0.0.1", 443, 0, 0))],
    ):
        with pytest.raises(FileProxyError):
            _validate_proxy_url(
                "https://files.example.com/a.png",
                allowed_hosts={"files.example.com"},
                allow_private=False,
                allow_http=False,
            )

    # Redirect to private/unlisted host rejected
    handler = _SafeRedirectHandler(allowed_hosts={"files.example.com"}, allow_private=False, allow_http=False)
    import urllib.request

    req = urllib.request.Request("https://files.example.com/a.png")
    with pytest.raises(FileProxyError):
        handler.redirect_request(req, BytesIO(b""), 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")


def test_f03_filename_sanitization_and_legacy_query_metric():
    safe = _sanitize_download_filename('report"\r\nX-Evil: 1;.pdf')
    assert "\r" not in safe and "\n" not in safe and '"' not in safe and ";" not in safe

    reg = MetricsRegistry()
    reg.record_legacy_query_access_token()
    prom = reg.render_prometheus()
    assert "nanshan_legacy_query_access_token_used_total 1" in prom
