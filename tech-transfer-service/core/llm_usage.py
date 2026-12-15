"""幂等 LLM Token 计量落库（Phase P4-R2 Batch E）。

位于 `core/`，仅依赖 `db`，供 `modules/ai`、`routes/ai` 与 `modules/recommendation_ops` 共用，避免模块循环依赖。
"""

from __future__ import annotations

import logging
from typing import Any

import db

logger = logging.getLogger(__name__)


def record_llm_usage_event(event: dict[str, Any], *, cursor_factory: Any = None, raise_on_error: bool = False) -> bool:
    """按 llm_call_id 幂等写入 LLM Token 计量事件（重复回传不重复计费）。"""
    call_id = str(event.get("llmCallId") or "").strip()[:96]
    if not call_id:
        return False
    usage_source = str(event.get("usageSource") or "unavailable").strip()
    if usage_source not in ("provider_reported", "estimated", "unavailable"):
        usage_source = "unavailable"
    get_cur = cursor_factory or db.get_cursor
    try:
        with get_cur(commit=True) as cur:
            cur.execute(
                """INSERT INTO ai_llm_usage_event
                   (llm_call_id, recommendation_id, execution_id, request_id, scene, stage,
                    provider, model, prompt_tokens, completion_tokens, cached_tokens, total_tokens,
                    usage_source, latency_ms, status, error_category)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (llm_call_id) DO UPDATE SET
                     recommendation_id=COALESCE(ai_llm_usage_event.recommendation_id, EXCLUDED.recommendation_id),
                     execution_id=COALESCE(ai_llm_usage_event.execution_id, EXCLUDED.execution_id),
                     prompt_tokens=COALESCE(ai_llm_usage_event.prompt_tokens, EXCLUDED.prompt_tokens),
                     completion_tokens=COALESCE(ai_llm_usage_event.completion_tokens, EXCLUDED.completion_tokens),
                     cached_tokens=COALESCE(ai_llm_usage_event.cached_tokens, EXCLUDED.cached_tokens),
                     total_tokens=COALESCE(ai_llm_usage_event.total_tokens, EXCLUDED.total_tokens),
                     latency_ms=COALESCE(ai_llm_usage_event.latency_ms, EXCLUDED.latency_ms),
                     usage_source=CASE WHEN ai_llm_usage_event.usage_source = 'unavailable'
                                       THEN EXCLUDED.usage_source ELSE ai_llm_usage_event.usage_source END,
                     status=CASE WHEN ai_llm_usage_event.status = 'unavailable'
                                 THEN EXCLUDED.status ELSE ai_llm_usage_event.status END,
                     error_category=CASE WHEN ai_llm_usage_event.status = 'unavailable'
                                         THEN EXCLUDED.error_category ELSE ai_llm_usage_event.error_category END
                   WHERE (ai_llm_usage_event.status = 'unavailable' AND EXCLUDED.status <> 'unavailable')
                      OR (ai_llm_usage_event.recommendation_id IS NULL AND EXCLUDED.recommendation_id IS NOT NULL)
                      OR (ai_llm_usage_event.execution_id IS NULL AND EXCLUDED.execution_id IS NOT NULL)""",
                (
                    call_id,
                    event.get("recommendationId"),
                    event.get("executionId"),
                    str(event.get("requestId") or "")[:64] or None,
                    str(event.get("scene") or "chat")[:32],
                    str(event.get("stage") or "unknown")[:32],
                    str(event.get("provider") or "")[:64],
                    str(event.get("model") or "")[:96],
                    event.get("promptTokens"),
                    event.get("completionTokens"),
                    event.get("cachedTokens"),
                    event.get("totalTokens"),
                    usage_source,
                    event.get("latencyMs"),
                    str(event.get("status") or "succeeded")[:24],
                    str(event.get("errorCategory") or "")[:64] or None,
                ),
            )
            changed = bool(cur.rowcount)
            if changed and event.get("runtimeConfigVersion") is not None:
                cur.execute(
                    """UPDATE ai_llm_usage_event SET runtime_config_version = %s, logical_call_id = %s,
                       provider_id = %s, model_id = %s, credential_version_id = %s, attempt_index = %s,
                       fallback_reason = %s, first_token_latency_ms = %s WHERE llm_call_id = %s""",
                    (
                        event["runtimeConfigVersion"],
                        event.get("logicalCallId"),
                        event.get("providerId"),
                        event.get("modelId"),
                        event.get("credentialVersionId"),
                        event.get("attemptIndex"),
                        event.get("fallbackReason"),
                        event.get("firstTokenLatencyMs"),
                        call_id,
                    ),
                )
            return changed
    except Exception as exc:
        if raise_on_error:
            raise
        logger.warning("LLM usage persistence failed: %s", type(exc).__name__)
        return False


def persist_agent_llm_usages(
    usages: Any,
    *,
    recommendation_id: str | None = None,
    execution_id: str | None = None,
    scene: str = "chat",
) -> int:
    """非阻塞批量幂等落库 Agent 回传的模型调用计量事件。"""
    if not isinstance(usages, list):
        return 0
    saved = 0
    for item in usages:
        if not isinstance(item, dict):
            continue
        enriched = dict(item)
        if recommendation_id and not enriched.get("recommendationId"):
            enriched["recommendationId"] = recommendation_id
        if execution_id and not enriched.get("executionId"):
            enriched["executionId"] = execution_id
        if scene and not enriched.get("scene"):
            enriched["scene"] = scene
        if record_llm_usage_event(enriched):
            saved += 1
    return saved
