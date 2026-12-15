"""Operations and service-to-service endpoints for Phase P10."""

from __future__ import annotations

import hmac
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from config import settings
from core.errors import ai_unavailable, bad_request, forbidden, not_found
from core.middleware import admin_identity
from core.rate_limit import check_user_rate
from core.response import success
from db import get_cursor
from modules.ai_runtime import admin, runtime, store
from modules.ai_runtime.schema import SCENES, SceneCode
from modules.ai_runtime.security import RuntimeFailure
from modules.ai_runtime.snapshots import bind_version, cache, report_instance

router = APIRouter(prefix=f"{settings.API_PREFIX}/admin/ai/runtime", tags=["admin-ai-runtime"])
internal = APIRouter(prefix="/internal/ai/runtime", tags=["internal-ai-runtime"])


def agent_identity(request: Request):
    token = settings.AI_RUNTIME_AGENT_TOKEN
    if not settings.AI_RUNTIME_ENABLED or len(token) < 32:
        raise not_found()
    supplied = request.headers.get("X-AI-Runtime-Token", "")
    if not hmac.compare_digest(token.encode(), supplied.encode()):
        raise forbidden("服务间鉴权失败")


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(pattern="^(system|user|assistant)$")
    content: str = Field(max_length=100_000)


class Generate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene: SceneCode
    version: int = Field(gt=0)
    messages: list[Message] = Field(min_length=1, max_length=16)
    timeout: float = Field(gt=0, le=60, allow_inf_nan=False)
    temperature: float = Field(ge=0, le=2, allow_inf_nan=False)
    max_tokens: int = Field(gt=0, le=8192)
    execution_id: str | None = Field(None, max_length=64)


class InstanceReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    pid: int = Field(gt=0, le=2_147_483_647)
    version: int | None = Field(None, gt=0)
    error: str | None = Field(None, pattern="^configuration_unavailable$")


@internal.get("/version", dependencies=[Depends(agent_identity)])
def current_version():
    try:
        snapshot = cache.current()
    except RuntimeFailure as exc:
        raise ai_unavailable(details={"category": exc.category}) from None
    return success({"version": snapshot.id, "hash": snapshot.digest})


@internal.post("/instances", dependencies=[Depends(agent_identity)])
def instance_report(body: InstanceReport):
    report_instance(str(body.id), "ai-agent", body.pid, body.version, body.error)
    return success({})


@internal.post("/complete", dependencies=[Depends(agent_identity)])
async def generate(body: Generate):
    if body.scene == "achievement_evaluation":
        raise forbidden("该业务仅供评估执行器调用")
    if sum(len(message.content) for message in body.messages) > 150_000:
        raise bad_request("模型输入过长")
    try:
        with bind_version(body.version, body.execution_id):
            result = await runtime.complete(
                body.scene,
                [message.model_dump() for message in body.messages],
                timeout=body.timeout,
                max_tokens=body.max_tokens,
                temperature=body.temperature,
            )
    except RuntimeFailure as exc:
        raise ai_unavailable(details={"category": exc.category}) from None
    return success(
        {
            "content": result.content,
            "usage": {
                key: runtime.token_count(result.usage.get(key))
                for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
        }
    )


@router.get("/config")
def configuration(actor: dict = Depends(admin_identity)):
    if not settings.AI_RUNTIME_ENABLED:
        return success({"enabled": False})
    with get_cursor() as cur:
        row = store.state(cur)
    return success(
        {
            "enabled": True,
            "revision": row["revision"],
            "activeVersion": row["active_version"],
            "draft": row["draft"],
            "verified": row["verified"],
            "scenes": [
                {
                    "code": code,
                    "label": scene.label,
                    "capabilities": sorted(scene.capabilities),
                    "internalOnly": scene.internal_only,
                }
                for code, scene in SCENES.items()
            ],
            "embedding": {"model": "hash", "dimensions": 64},
        }
    )


@router.put("/draft")
def save_draft(body: admin.DraftWrite, actor: dict = Depends(admin_identity)):
    return success(admin.save_draft(body, actor))


@router.post("/draft/validate")
def validate(body: admin.Write, actor: dict = Depends(admin_identity)):
    return success(admin.validate_draft(body))


@router.post("/draft/publish")
def publish(body: admin.PublishWrite, request: Request, actor: dict = Depends(admin_identity)):
    return success(admin.publish(actor, body, request))


@router.post("/versions/{version_id}/rollback")
def rollback(version_id: int, body: admin.PublishWrite, request: Request, actor: dict = Depends(admin_identity)):
    if not 0 < version_id < 2**63:
        raise bad_request("配置版本无效")
    try:
        return success(admin.publish(actor, body, request, rollback=version_id))
    except RuntimeFailure as exc:
        raise not_found("找不到配置版本", {"category": exc.category}) from None


@router.get("/versions")
def versions(actor: dict = Depends(admin_identity)):
    admin._guard()
    with get_cursor() as cur:
        cur.execute(
            """SELECT id, schema_version, content_hash, published_at, published_by, rollback_of
               FROM ai_runtime_version ORDER BY id DESC LIMIT 100"""
        )
        return success([dict(row) for row in cur.fetchall()])


@router.get("/credentials")
def credentials(actor: dict = Depends(admin_identity)):
    admin._guard()
    with get_cursor() as cur:
        cur.execute(
            """SELECT id::text, provider_id, created_at, previous_id::text, revoked_at, invalidated_at
               FROM ai_runtime_credential ORDER BY created_at DESC LIMIT 500"""
        )
        return success([dict(row) for row in cur.fetchall()])


@router.post("/credentials")
def credential_create(body: admin.CredentialWrite, request: Request, actor: dict = Depends(admin_identity)):
    try:
        return success(admin.create_credential(actor, body, request))
    except RuntimeFailure as exc:
        raise bad_request("无法保存访问密钥", {"category": exc.category}) from None


@router.post("/credentials/{credential_id}/revoke")
def credential_revoke(credential_id: UUID, body: admin.Write, request: Request, actor: dict = Depends(admin_identity)):
    return success(admin.revoke_credential(actor, credential_id, body, request))


@router.post("/models/test")
def test_model(body: admin.ModelProbe, actor: dict = Depends(admin_identity)):
    check_user_rate(actor["userId"], "ai_runtime_probe", limit=12, window_s=60)
    try:
        return success(admin.probe_configuration(body, actor))
    except RuntimeFailure as exc:
        raise bad_request("服务正在检测，请稍后重试", {"category": exc.category}) from None


class Discover(admin.Write):
    credential_id: UUID = Field(alias="credentialId")


@router.post("/providers/{provider_id}/discover-models")
def discover(provider_id: str, body: Discover, actor: dict = Depends(admin_identity)):
    admin._guard()
    check_user_rate(actor["userId"], "ai_runtime_probe", limit=12, window_s=60)
    with get_cursor() as cur:
        row = store.state(cur)
        admin._revision(row, body.revision)
        provider = admin._provider(row, provider_id)
    try:
        return success(admin.discover_models(provider, body.credential_id))
    except RuntimeFailure as exc:
        raise bad_request("无法自动读取模型，可手动填写模型名称", {"category": exc.category}) from None


@router.get("/instances")
def instances(actor: dict = Depends(admin_identity)):
    admin._guard()
    with get_cursor() as cur:
        cur.execute(
            """SELECT id::text, role, pid, applied_version, last_error, synced_at, heartbeat_at,
                      heartbeat_at >= now() - interval '10 seconds' AS online
               FROM ai_runtime_instance WHERE heartbeat_at >= now() - interval '1 day'
               ORDER BY heartbeat_at DESC LIMIT 200"""
        )
        return success([dict(row) for row in cur.fetchall()])


@router.get("/health")
def health(actor: dict = Depends(admin_identity)):
    admin._guard()
    with get_cursor() as cur:
        cur.execute(
            """SELECT model_id, provider_id, count(*) AS attempts,
                      count(*) FILTER (WHERE status = 'succeeded') AS successes,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
                      percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
                      percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms) AS p99,
                      percentile_cont(0.95) WITHIN GROUP (ORDER BY first_token_latency_ms) AS first_token_p95,
                      count(*) FILTER (WHERE fallback_reason IS NOT NULL) AS fallback_attempts,
                      max(created_at) AS last_attempt
               FROM ai_llm_usage_event WHERE runtime_config_version IS NOT NULL
                   AND created_at >= now() - interval '24 hours'
               GROUP BY model_id, provider_id ORDER BY attempts DESC LIMIT 200"""
        )
        return success({"windowHours": 24, "models": [dict(row) for row in cur.fetchall()]})


@router.get("/events")
def events(actor: dict = Depends(admin_identity)):
    admin._guard()
    with get_cursor() as cur:
        cur.execute(
            """SELECT * FROM (
                 SELECT llm_call_id, runtime_config_version, scene, model_id, attempt_index,
                        fallback_reason, error_category, status, created_at FROM ai_llm_usage_event
                 WHERE runtime_config_version IS NOT NULL AND (fallback_reason IS NOT NULL OR status = 'failed')
                 UNION ALL
                 SELECT 'health-' || id, runtime_config_version, NULL, model_id, NULL, NULL,
                        COALESCE(category, event), event, occurred_at FROM ai_runtime_health_event
               ) events ORDER BY created_at DESC LIMIT 100"""
        )
        return success([dict(row) for row in cur.fetchall()])


@router.get("/usage")
def usage(actor: dict = Depends(admin_identity)):
    admin._guard()
    with get_cursor() as cur:
        cur.execute(
            """SELECT model_id, usage_source, count(*) AS attempts, sum(prompt_tokens) AS prompt_tokens,
                      sum(completion_tokens) AS completion_tokens, sum(cached_tokens) AS cached_tokens,
                      sum(total_tokens) AS total_tokens
               FROM ai_llm_usage_event WHERE runtime_config_version IS NOT NULL
                   AND created_at >= now() - interval '24 hours'
               GROUP BY model_id, usage_source ORDER BY model_id LIMIT 300"""
        )
        return success({"windowHours": 24, "models": [dict(row) for row in cur.fetchall()]})
