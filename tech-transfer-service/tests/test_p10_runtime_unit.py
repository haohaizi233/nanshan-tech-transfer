"""P10 validation, safety and compatibility tests without external providers."""

from __future__ import annotations

import json
import socket
from uuid import uuid4

import anyio
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from config import settings
from modules.ai_runtime import security, store
from modules.ai_runtime.adapter import classify
from modules.ai_runtime.runtime import effective_parameters
from modules.ai_runtime.schema import Configuration, Model, Parameters, Provider, SceneRoute
from modules.ai_runtime.snapshots import SnapshotCache


def test_authenticated_key_binding(monkeypatch):
    monkeypatch.setattr(settings, "AI_RUNTIME_ENCRYPTION_ACTIVE_KEY", "old")
    monkeypatch.setattr(settings, "AI_RUNTIME_ENCRYPTION_KEYS", json.dumps({"old": Fernet.generate_key().decode()}))
    credential_id = str(uuid4())
    key_id, encrypted = security.encrypt_secret(credential_id, "enterprise", "fixture-private-key")
    row = {"encryption_key_id": key_id, "encrypted_secret": encrypted, "id": credential_id, "provider_id": "enterprise"}
    assert b"fixture-private-key" not in encrypted
    assert security.decrypt_secret(row) == "fixture-private-key"
    with pytest.raises(security.RuntimeFailure, match="credential_encryption_unavailable"):
        security.decrypt_secret({**row, "provider_id": "other"})
    with pytest.raises(security.RuntimeFailure, match="credential_encryption_unavailable"):
        security.decrypt_secret({**row, "encrypted_secret": encrypted[:20] + encrypted[21:]})
    with pytest.raises(security.RuntimeFailure, match="invalid_credential"):
        security.encrypt_secret(credential_id, "enterprise", "Bearer\r\nexample")


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/example",
        "https://user:password@model.example/v1",
        "https://model.example/v1?secret=value",
        "https://model.example/v1#fragment",
        "https://model.example/../v1",
        "https://model.example/%2f/v1",
        "http://model.example/v1",
        "https://unapproved.example/v1",
    ],
)
def test_forbidden_endpoints(monkeypatch, url):
    monkeypatch.setattr(settings, "AI_RUNTIME_EXTERNAL_ORIGINS", '["https://model.example:443"]')
    provider = Provider(id="outside", name="Approved", url=url, boundary="approved_external")
    with pytest.raises(security.RuntimeFailure, match="address_not_approved"):
        security.endpoint_policy(provider)


def test_dns_pin_and_reject_mixed_resolution(monkeypatch):
    monkeypatch.setattr(settings, "AI_RUNTIME_EXTERNAL_ORIGINS", '["https://model.example:443"]')
    provider = Provider(id="outside", name="Approved", url="https://model.example/v1", boundary="approved_external")

    def answer(ip):
        return socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443)

    async def public(*args, **kwargs):
        return [answer("8.8.8.8")]

    monkeypatch.setattr(anyio, "getaddrinfo", public)
    url, headers, options = anyio.run(security.pinned_url, provider, "chat/completions")
    assert url == "https://8.8.8.8:443/v1/chat/completions"
    assert headers == {"Host": "model.example:443"}
    assert options == {"sni_hostname": "model.example"}

    async def mixed(*args, **kwargs):
        return [answer("8.8.8.8"), answer("169.254.169.254")]

    monkeypatch.setattr(anyio, "getaddrinfo", mixed)
    with pytest.raises(security.RuntimeFailure, match="address_not_approved"):
        anyio.run(security.pinned_url, provider, "chat/completions")


def test_internal_origin_allows_exact_host_cidr_only(monkeypatch):
    provider = Provider(id="selfhosted", name="Selfhosted", url="http://43.138.138.200:8588/v1", boundary="internal")

    async def resolved(*args, **kwargs):
        return [(None, None, None, None, ("43.138.138.200", 8588))]

    monkeypatch.setattr(anyio, "getaddrinfo", resolved)
    monkeypatch.setattr(
        settings,
        "AI_RUNTIME_INTERNAL_ORIGINS",
        '{"http://43.138.138.200:8588":["43.138.138.200/32"]}',
    )
    url, headers, _ = anyio.run(security.pinned_url, provider, "chat/completions")
    assert url == "http://43.138.138.200:8588/v1/chat/completions"
    assert headers == {"Host": "43.138.138.200:8588"}

    monkeypatch.setattr(
        settings,
        "AI_RUNTIME_INTERNAL_ORIGINS",
        '{"http://43.138.138.200:8588":["43.138.138.0/24"]}',
    )
    with pytest.raises(security.RuntimeFailure, match="address_not_approved"):
        anyio.run(security.pinned_url, provider, "chat/completions")


def test_external_origin_allows_fake_ip_only_in_local(monkeypatch):
    provider = Provider(id="ds", name="DeepSeek", url="https://api.deepseek.com/v1", boundary="approved_external")

    async def resolved(*args, **kwargs):
        return [(None, None, None, None, ("198.18.0.207", 443))]

    monkeypatch.setattr(anyio, "getaddrinfo", resolved)
    monkeypatch.setattr(settings, "AI_RUNTIME_EXTERNAL_ORIGINS", '["https://api.deepseek.com:443"]')

    monkeypatch.setattr(settings, "APP_ENV", "local")
    url, headers, options = anyio.run(security.pinned_url, provider, "chat/completions")
    assert url == "https://198.18.0.207:443/v1/chat/completions"
    assert headers == {"Host": "api.deepseek.com:443"}
    assert options == {"sni_hostname": "api.deepseek.com"}

    monkeypatch.setattr(settings, "APP_ENV", "prod")
    with pytest.raises(security.RuntimeFailure, match="address_not_approved"):
        anyio.run(security.pinned_url, provider, "chat/completions")


@pytest.mark.parametrize(
    "bad",
    [
        {"temperature": float("nan")},
        {"top_p": float("inf")},
        {"max_output_tokens": 100_000},
        {"max_concurrency": True},
        {"temperature": "0.6"},
        {"unknown": 1},
    ],
)
def test_parameter_input_is_strict(bad):
    with pytest.raises(ValidationError):
        Parameters.model_validate(bad)


def test_route_parameters_override_defaults_but_stay_bounded():
    model = Model(
        id="primary",
        name="Primary",
        provider_id="enterprise",
        upstream_id="a",
        parameters=Parameters(temperature=0.4, timeout_seconds=5),
        output_limit=300,
    )
    route = SceneRoute(
        scene="graph_analysis",
        targets=("primary",),
        parameters=Parameters(temperature=0.8, max_output_tokens=700, timeout_seconds=10),
    )
    params, timeout, concurrency = effective_parameters(model, route, temperature=0.1, timeout=1, max_tokens=250)
    assert params == {"temperature": 0.8, "max_tokens": 250}
    assert timeout == 1
    assert concurrency == 8


def test_routes_reject_missing_capabilities_and_protected_external_targets():
    outside = Provider(id="outside", name="Outside", url="https://model.example", boundary="approved_external")
    model = Model(id="target", name="Target", provider_id="outside", upstream_id="a", enabled=True)
    route = SceneRoute(scene="graph_analysis", targets=("target",))
    with pytest.raises(ValidationError, match="capabilities"):
        Configuration(providers=(outside,), models=(model,), routes=(route,))
    model = model.model_copy(update={"capabilities": ("text", "json")})
    with pytest.raises(ValidationError, match="scene policy"):
        Configuration(providers=(outside,), models=(model,), routes=(route,))


def test_incompatible_new_snapshot_keeps_confirmed_content(monkeypatch):
    from modules.ai_runtime.schema import content_hash

    content = Configuration().model_dump(mode="json")
    expected = content_hash(content)
    current = [1]
    monkeypatch.setattr(store, "active_version", lambda: current[0])
    monkeypatch.setattr(
        store,
        "version",
        lambda number: {"schema_version": number, "content": content, "content_hash": expected},
    )
    cache = SnapshotCache()
    cache.refresh()
    old = cache.current()
    with pytest.raises(ValidationError):
        old.config.providers = ()
    current[0] = 2
    cache.refresh()
    assert cache.current() is old
    assert cache.status() == (1, "configuration_integrity_error")


@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        (401, "", "credential_invalid"),
        (403, "", "access_denied"),
        (400, "content_filter", "content_blocked"),
        (429, "insufficient_quota", "quota_exhausted"),
        (429, "", "rate_limited"),
        (404, "", "model_unavailable"),
        (502, "", "upstream_unavailable"),
        (422, "", "invalid_parameters"),
    ],
)
def test_error_classification_does_not_include_UPSTREAM_body(status, code, expected):
    reason = classify(status, json.dumps({"error": {"code": code, "message": "fixture-secret"}}).encode(), "9")
    assert str(reason) == expected
    assert "fixture-secret" not in str(reason)
    if expected == "rate_limited":
        assert reason.retry_after == 9
