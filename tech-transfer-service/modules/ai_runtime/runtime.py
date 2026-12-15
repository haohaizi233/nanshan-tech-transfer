"""Shared model routing with a single deadline and credential checks on every dispatch."""

from __future__ import annotations

import json
import logging
from time import monotonic
from uuid import uuid4

import anyio

from core.llm_usage import record_llm_usage_event
from core.response import get_request_id
from modules.ai_runtime import store
from modules.ai_runtime.adapter import ADAPTERS, Completion
from modules.ai_runtime.schema import SCENES, content_hash
from modules.ai_runtime.security import RuntimeFailure
from modules.ai_runtime.snapshots import cache, execution_id

log = logging.getLogger(__name__)
_STOP = {"invalid_parameters", "access_denied", "content_blocked", "address_not_approved", "sensitive_output"}
_HEALTH_FAILURES = {
    "upstream_unavailable",
    "timeout",
    "network_error",
    "rate_limited",
    "quota_exhausted",
    "stream_interrupted",
    "model_unavailable",
    "invalid_response",
    "empty_response",
}


def effective_parameters(model, route, *, max_tokens, temperature, timeout):
    system = {
        "temperature": temperature,
        "max_output_tokens": max_tokens,
        "timeout_seconds": timeout,
        "max_concurrency": 8,
    }
    system.update(model.parameters.model_dump(exclude_none=True))
    system.update(route.parameters.model_dump(exclude_none=True))
    seconds = min(timeout, system.pop("timeout_seconds"))
    concurrency = system.pop("max_concurrency")
    scene = SCENES[route.scene]
    system["max_tokens"] = min(
        system.pop("max_output_tokens"), max_tokens, scene.output_limit, model.output_limit or scene.output_limit
    )
    if "thinking_enabled" in system:
        system["enable_thinking"] = system.pop("thinking_enabled")
    return system, seconds, concurrency


def token_count(value):
    return value if type(value) is int and 0 <= value <= 2_147_483_647 else None


def record_attempt(event, result: Completion | None, reason: str | None, started: float) -> None:
    usage = result.usage if result else {}
    details = usage.get("prompt_tokens_details")
    measured = {
        "promptTokens": token_count(usage.get("prompt_tokens")),
        "completionTokens": token_count(usage.get("completion_tokens")),
        "cachedTokens": token_count(details.get("cached_tokens")) if isinstance(details, dict) else None,
        "totalTokens": token_count(usage.get("total_tokens")),
    }
    record_llm_usage_event(
        {
            **event,
            **measured,
            "usageSource": "provider_reported"
            if any(item is not None for item in measured.values())
            else "unavailable",
            "status": "failed" if reason else "succeeded",
            "errorCategory": reason,
            "latencyMs": int((monotonic() - started) * 1000),
            "firstTokenLatencyMs": result.first_token_ms if result else None,
        }
    )


async def _db(fn, *args):
    return await anyio.to_thread.run_sync(fn, *args, abandon_on_cancel=True)


def _validate_json(content: str) -> None:
    raw = content.strip()
    if raw.startswith("```"):
        raw = raw.partition("\n")[2].removesuffix("```").strip()
    if raw.startswith("<think>") and "</think>" in raw:
        raw = raw.partition("</think>")[2].strip()
    try:
        if not isinstance(json.loads(raw), dict):
            raise ValueError
    except ValueError:
        raise RuntimeFailure("invalid_json") from None


async def complete(
    scene_code: str,
    messages: list[dict],
    *,
    timeout: float,
    max_tokens: int,
    temperature: float,
    stream: bool = False,
    progress=None,
) -> Completion:
    started = monotonic()
    scene = SCENES[scene_code]
    budget = min(timeout, scene.budget)
    # Reserve part of the caller's budget for domain validation and persistence.
    deadline = started + max(0, budget - min(0.25, budget * 0.05))
    try:
        with anyio.fail_after(max(0.0, deadline - monotonic())):
            return await _route(scene_code, messages, deadline, max_tokens, temperature, stream, progress)
    except TimeoutError:
        raise RuntimeFailure("timeout") from None


async def _route(scene_code, messages, deadline, max_tokens, temperature, stream, progress):
    snapshot = await _db(cache.select)
    config = snapshot.config
    route = next((item for item in config.routes if item.scene == scene_code), None)
    if not route:
        raise RuntimeFailure("route_unavailable")
    models = {model.id: model for model in config.models}
    providers = {provider.id: provider for provider in config.providers}
    logical_id = f"llm-{uuid4().hex}"
    request_id = get_request_id()
    attempt = 0
    failure = "model_unavailable"
    targets = route.targets if route.automatic_failover else route.targets[:1]
    for index, target in enumerate(targets):
        model = models[target]
        provider = providers[model.provider_id]
        if stream and "stream" not in model.capabilities:
            continue
        target_key = store.connection_fingerprint(model, provider)
        provider_key = content_hash({"provider": store.provider_fingerprint(provider)})
        try:
            await _db(store.ensure_provider_available, provider_key)
        except RuntimeFailure as exc:
            failure = exc.category
            continue
        for credential_id in model.credential_ids:
            remaining = deadline - monotonic()
            if remaining <= 0.025 or attempt >= 8:
                raise RuntimeFailure(failure)
            attempt_budget = remaining if index + 1 == len(targets) else remaining * 0.67
            params, seconds, concurrency = effective_parameters(
                model,
                route,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=attempt_budget,
            )
            try:
                lease, probe = await _db(store.permit, target_key, concurrency, remaining + 1)
            except RuntimeFailure as exc:
                failure = exc.category
                break
            attempted = False
            result = None
            sent = False
            reason = "attempt_outcome_unknown"
            health = "ignored"
            retry_after = None

            def emit(text, count):
                nonlocal sent
                sent = True
                if progress:
                    progress(text, count)

            event = {
                "llmCallId": f"llm-{uuid4().hex}",
                "logicalCallId": logical_id,
                "scene": scene_code,
                "stage": scene_code,
                "provider": provider.id,
                "model": model.upstream_id,
                "providerId": provider.id,
                "modelId": model.id,
                "credentialVersionId": str(credential_id),
                "runtimeConfigVersion": snapshot.id,
                "attemptIndex": attempt + 1,
                "fallbackReason": failure if attempt or target != targets[0] else None,
                "requestId": request_id,
                "executionId": execution_id(),
            }
            attempt_started = 0.0

            async def authorize_dispatch(provider=provider, credential=credential_id, provider_key=provider_key):
                nonlocal attempt, attempted, attempt_started
                await _db(store.ensure_provider_available, provider_key)
                secret = await _db(store.model_secret, provider, credential)
                attempt += 1
                attempted = True
                attempt_started = monotonic()
                return secret

            try:
                result = await ADAPTERS[provider.adapter].complete(
                    provider,
                    model,
                    authorize_dispatch,
                    messages,
                    params,
                    min(seconds, deadline - monotonic()),
                    stream=stream,
                    structured=True,
                    progress=emit if stream else None,
                )
                _validate_json(result.content)
                reason = None
                health = "succeeded"
                return result
            except RuntimeFailure as exc:
                failure = reason = exc.category
                retry_after = exc.retry_after
                if reason in _HEALTH_FAILURES:
                    health = "failed"
                if reason == "credential_invalid":
                    await _db(store.invalidate_credential, credential_id)
                if retry_after is not None:
                    await _db(store.cool_provider, provider_key, retry_after)
                if sent or reason in _STOP:
                    raise RuntimeFailure(reason) from None
                if reason not in {"credential_invalid", "credential_unavailable"}:
                    break
            finally:
                with anyio.move_on_after(0.1, shield=True):
                    if attempted:
                        await _db(record_attempt, event, result, reason, attempt_started)
                try:
                    with anyio.move_on_after(0.1, shield=True):
                        await _db(
                            store.finish_permit,
                            target_key,
                            lease,
                            probe,
                            health,
                            route.failure_threshold,
                            route.cooldown_seconds,
                            retry_after,
                            route,
                            model.id,
                            snapshot.id,
                            reason,
                        )
                except Exception:
                    log.warning("AI runtime circuit feedback unavailable")
    raise RuntimeFailure(failure)
