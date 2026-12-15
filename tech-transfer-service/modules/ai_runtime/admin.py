"""Admin service for drafts, proof of connectivity, publication and credential rotation."""

from __future__ import annotations

import hashlib
import hmac
import json
from uuid import UUID

import anyio
from fastapi import Request
from psycopg2.extras import Json
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from config import settings
from core.errors import bad_request, conflict, forbidden, not_found
from core.response import get_request_id
from db import get_cursor
from modules.ai_runtime import store
from modules.ai_runtime.adapter import ADAPTERS
from modules.ai_runtime.schema import Configuration, Slug, content_hash
from modules.ai_runtime.security import RuntimeFailure, decrypt_secret, encrypt_secret, endpoint_policy
from modules.ai_runtime.snapshots import cache, notify
from modules.audit.service import record
from modules.security.step_up import require_admin_step_up


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, populate_by_name=True)
    revision: int = Field(ge=0, strict=True)


class DraftWrite(Write):
    configuration: Configuration


class PublishWrite(Write):
    expected_active_version: int | None = Field(alias="expectedActiveVersion", ge=1, strict=True)


class CredentialWrite(Write):
    id: UUID
    provider_id: Slug = Field(alias="providerId")
    secret: SecretStr
    previous_id: UUID | None = Field(None, alias="previousId")


class CredentialPreview(Write):
    id: UUID
    provider_id: Slug = Field(alias="providerId")
    secret_hash: str = Field(alias="secretHash", pattern=r"^[a-f0-9]{64}$")
    previous_id: UUID | None = Field(None, alias="previousId")


class ModelProbe(Write):
    model_id: Slug = Field(alias="modelId")


def _audit(cur, actor, action, target, details):
    record(
        f"ai.runtime.{action}",
        "ai_runtime",
        target,
        actor["userId"],
        actor.get("userNo"),
        details=details,
        request_id=get_request_id(),
        cur=cur,
    )


def _revision(row, revision):
    if row["revision"] != revision:
        raise conflict("配置已变更，请刷新后重试", {"revision": row["revision"]})


def _parse(schema, data):
    try:
        return schema.model_validate(data)
    except ValidationError:
        raise bad_request("请检查配置参数", {"category": "invalid_configuration"}) from None


def _guard():
    if not settings.AI_RUNTIME_ENABLED:
        raise not_found("模型治理尚未启用")


def save_draft(body: DraftWrite, actor: dict) -> dict:
    _guard()
    with get_cursor(commit=True) as cur:
        row = store.state(cur, lock=True)
        data = body.configuration.model_dump(mode="json")
        if data == row["draft"]:
            return {"revision": row["revision"]}
        _revision(row, body.revision)
        if data["routes"] != row["draft"]["routes"] and not (
            actor.get("isSuperAdmin") or {"*", "ai.routing.manage"}.intersection(actor.get("permissions", []))
        ):
            raise forbidden("当前账号缺少业务模型分配权限")
        try:
            for provider in body.configuration.providers:
                endpoint_policy(provider)
        except RuntimeFailure as exc:
            raise bad_request("连接地址未获批准", {"category": exc.category}) from None
        providers = {provider.id: provider for provider in body.configuration.providers}
        verified = {
            model.id: row["verified"][model.id]
            for model in body.configuration.models
            if row["verified"].get(model.id, {}).get("fingerprint")
            == store.connection_fingerprint(model, providers[model.provider_id])
        }
        cur.execute(
            "UPDATE ai_runtime_configuration SET draft = %s, verified = %s, revision = revision + 1 WHERE singleton",
            (Json(data), Json(verified)),
        )
        changes = {}
        for collection, key in (("providers", "id"), ("models", "id"), ("routes", "scene")):
            before = {item[key]: item for item in row["draft"][collection]}
            after = {item[key]: item for item in data[collection]}
            changes[collection] = {
                "added": sorted(after.keys() - before.keys()),
                "removed": sorted(before.keys() - after.keys()),
                "updated": sorted(item for item in before.keys() & after.keys() if before[item] != after[item]),
            }
        _audit(
            cur,
            actor,
            "draft.updated",
            "draft",
            {"before": content_hash(row["draft"]), "after": content_hash(data), "resources": changes},
        )
    return {"revision": body.revision + 1}


def _validate(cur, config, verified, *, require_proof=True):
    try:
        store.validate_publish(cur, config, verified, require_proof=require_proof)
    except RuntimeFailure as exc:
        raise bad_request("部分模型或访问密钥尚未通过验证", {"category": exc.category}) from None


def validate_draft(body: Write):
    _guard()
    with get_cursor() as cur:
        row = store.state(cur)
        _revision(row, body.revision)
        _validate(cur, Configuration.model_validate(row["draft"]), row["verified"])
    return {"revision": body.revision, "valid": True}


def publish(actor: dict, body: PublishWrite, request: Request | None = None, rollback: int | None = None):
    _guard()
    action = "rollback" if rollback else "publish"
    historical = store.version(rollback) if rollback else None
    with get_cursor(commit=True) as cur:
        row = store.state(cur, lock=True)
        _revision(row, body.revision)
        if row["active_version"] != body.expected_active_version:
            raise conflict("生效版本已变更，请刷新后重试")
        config = Configuration.model_validate(historical["content"] if historical else row["draft"])
        _validate(cur, config, row["verified"], require_proof=not bool(historical))
        grant = require_admin_step_up(
            cur,
            request,
            actor,
            purpose=f"admin_ai_runtime_{action}",
            target_resource=rollback or "draft",
            operation_context={
                "revision": row["revision"],
                "activeVersion": row["active_version"],
                "targetVersion": rollback,
                "contentHash": content_hash(config.model_dump(mode="json")),
            },
        )
        version, digest = store.insert_version(cur, config, actor["userId"], rollback_of=rollback)
        _audit(
            cur,
            actor,
            action,
            version,
            {"from": row["active_version"], "hash": digest, "rollbackOf": rollback, "stepUpGrantId": grant.get("id")},
        )
    notify(version, digest)
    cache.refresh()
    return {"version": version, "contentHash": digest, "revision": body.revision + 1}


def _provider(row, provider_id):
    config = Configuration.model_validate(row["draft"])
    provider = next((item for item in config.providers if item.id == provider_id), None)
    if not provider:
        raise not_found("草稿中找不到该服务")
    return provider


def _credential_grant(cur, actor, request, row, provider, target, previous, secret_hash):
    return require_admin_step_up(
        cur,
        request,
        actor,
        purpose="admin_ai_runtime_credential",
        target_resource=target,
        operation_context={
            "action": "create",
            "revision": row["revision"],
            "activeVersion": row["active_version"],
            "providerFingerprint": store.provider_fingerprint(provider),
            "previous": str(previous) if previous else None,
            "secretHash": secret_hash,
        },
    )


def create_credential(actor: dict, body: CredentialWrite, request: Request | None = None):
    _guard()
    secret = body.secret.get_secret_value()
    key_id, ciphertext = encrypt_secret(str(body.id), body.provider_id, secret)
    with get_cursor(commit=True) as cur:
        row = store.state(cur, lock=True)
        provider = _provider(row, body.provider_id)
        prev = str(body.previous_id) if body.previous_id else None
        fingerprint = store.provider_fingerprint(provider)
        cur.execute("SELECT * FROM ai_runtime_credential WHERE id = %s", (str(body.id),))
        existing = cur.fetchone()
        if existing:
            if existing["provider_fingerprint"] == fingerprint and str(existing["previous_id"] or "") == (prev or ""):
                if hmac.compare_digest(decrypt_secret(existing), secret):
                    return {"id": str(body.id)}
            raise conflict("访问密钥标识已使用")
        _revision(row, body.revision)
        if prev:
            cur.execute("SELECT provider_id FROM ai_runtime_credential WHERE id = %s", (prev,))
            previous = cur.fetchone()
            if not previous or previous["provider_id"] != provider.id:
                raise bad_request("旧访问密钥不属于该服务")
        grant = _credential_grant(
            cur, actor, request, row, provider, body.id, body.previous_id, hashlib.sha256(secret.encode()).hexdigest()
        )
        cur.execute(
            """INSERT INTO ai_runtime_credential(id, provider_id, provider_fingerprint, encryption_key_id,
                   encrypted_secret, created_by, previous_id) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (str(body.id), provider.id, fingerprint, key_id, ciphertext, actor["userId"], prev),
        )
        _audit(
            cur,
            actor,
            "credential.created",
            body.id,
            {"provider": provider.id, "previous": prev, "stepUpGrantId": grant.get("id")},
        )
    return {"id": str(body.id)}


def revoke_credential(actor: dict, credential_id: UUID, body: Write, request: Request | None = None):
    _guard()
    with get_cursor(commit=True) as cur:
        row = store.state(cur, lock=True)
        cur.execute(
            "SELECT provider_id, revoked_at FROM ai_runtime_credential WHERE id = %s FOR UPDATE", (str(credential_id),)
        )
        credential = cur.fetchone()
        if not credential:
            raise not_found("找不到访问密钥")
        if credential["revoked_at"]:
            return {"id": str(credential_id), "revoked": True}
        _revision(row, body.revision)
        grant = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_ai_runtime_credential",
            target_resource=credential_id,
            operation_context={
                "action": "revoke",
                "revision": row["revision"],
                "activeVersion": row["active_version"],
                "provider": credential["provider_id"],
            },
        )
        cur.execute("UPDATE ai_runtime_credential SET revoked_at = now() WHERE id = %s", (str(credential_id),))
        _audit(
            cur,
            actor,
            "credential.revoked",
            credential_id,
            {"provider": credential["provider_id"], "stepUpGrantId": grant.get("id")},
        )
    return {"id": str(credential_id), "revoked": True}


def probe_configuration(body: ModelProbe, actor: dict):
    _guard()
    with get_cursor() as cur:
        row = store.state(cur)
        _revision(row, body.revision)
        config = Configuration.model_validate(row["draft"])
        model = next((item for item in config.models if item.id == body.model_id), None)
        if not model or model.kind != "generation":
            raise not_found("找不到可测试的生成模型")
        provider = _provider(row, model.provider_id)
    fingerprint = store.connection_fingerprint(model, provider)
    key = content_hash({"test": provider.url.rstrip("/")})
    lease, probe = store.permit(key, 1, 25)
    ok = False
    category = None
    capabilities = set()
    try:
        capabilities = anyio.run(verify_model, provider, model)
        ok = True
    except RuntimeFailure as exc:
        category = exc.category
    finally:
        store.finish_permit(key, lease, probe, "failed", 1, 1, 2)
    with get_cursor(commit=True) as cur:
        row = store.state(cur, lock=True)
        _revision(row, body.revision)
        proof = dict(row["verified"])
        if ok:
            proof[model.id] = {"fingerprint": fingerprint, "capabilities": sorted(capabilities)}
        else:
            proof.pop(model.id, None)
        cur.execute("UPDATE ai_runtime_configuration SET verified = %s WHERE singleton", (Json(proof),))
        _audit(cur, actor, "model.tested", model.id, {"ok": ok, "category": category})
    return {"ok": ok, "capabilities": sorted(capabilities), "category": category}


async def verify_model(provider, model) -> set[str]:
    if model.kind != "generation" or not model.credential_ids:
        raise RuntimeFailure("credential_unavailable")
    verified = {"text"}
    if "json" in model.capabilities:
        verified.add("json")
    if "stream" in model.capabilities:
        verified.add("stream")
    if "reasoning" in model.capabilities and (
        model.parameters.reasoning_effort is not None or model.parameters.thinking_enabled is not None
    ):
        verified.add("reasoning")
    messages = [{"role": "user", "content": 'Respond with exactly this JSON object: {"ready":true}'}]
    params = model.parameters.model_dump(exclude_none=True)
    params.pop("timeout_seconds", None)
    params.pop("max_concurrency", None)
    params["max_tokens"] = min(params.pop("max_output_tokens", 128), 128)
    if "thinking_enabled" in params:
        params["enable_thinking"] = params.pop("thinking_enabled")
    try:
        with anyio.fail_after(20):
            for credential in model.credential_ids:

                async def authorize(credential=credential):
                    return await anyio.to_thread.run_sync(store.model_secret, provider, credential)

                for streaming in (False, True) if "stream" in verified else (False,):
                    result = await ADAPTERS[provider.adapter].complete(
                        provider,
                        model,
                        authorize,
                        messages,
                        params,
                        5,
                        stream=streaming,
                        structured="json" in verified,
                    )
                    if "json" in verified:
                        try:
                            if json.loads(result.content).get("ready") is not True:
                                raise ValueError
                        except (ValueError, AttributeError):
                            raise RuntimeFailure("invalid_json") from None
    except TimeoutError:
        raise RuntimeFailure("timeout") from None
    return verified


def discover_models(provider, credential_id):
    key = content_hash({"test": provider.url.rstrip("/")})
    lease, probe = store.permit(key, 1, 8)
    try:
        secret = store.model_secret(provider, credential_id)
        return anyio.run(ADAPTERS[provider.adapter].discover, provider, secret)
    finally:
        store.finish_permit(key, lease, probe, "failed", 1, 1, 2)


def resolve_preview(actor, purpose, target, body):
    if purpose == "admin_ai_runtime_publish" and target == "draft":
        return publish(actor, _parse(PublishWrite, body))
    if purpose == "admin_ai_runtime_rollback" and target.isdecimal() and 0 < len(target) <= 18:
        return publish(actor, _parse(PublishWrite, body), rollback=int(target))
    if purpose == "admin_ai_runtime_credential":
        try:
            credential_id = UUID(target)
        except ValueError:
            raise bad_request("访问密钥标识无效") from None
        if "secretHash" in body:
            _guard()
            parsed = _parse(CredentialPreview, body)
            if parsed.id != credential_id:
                raise bad_request("访问密钥标识无效")
            with get_cursor() as cur:
                state = store.state(cur)
                _revision(state, parsed.revision)
                provider = _provider(state, parsed.provider_id)
                return _credential_grant(
                    cur, actor, None, state, provider, credential_id, parsed.previous_id, parsed.secret_hash
                )
        return revoke_credential(actor, credential_id, _parse(Write, body))
    raise bad_request("配置操作目标无效")
