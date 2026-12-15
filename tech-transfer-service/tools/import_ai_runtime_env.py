"""Stage legacy providers in an empty runtime draft without touching live configuration."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from psycopg2.extras import Json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings
from db import get_cursor
from modules.ai_runtime import store
from modules.ai_runtime.schema import Configuration, Model, Parameters, Provider
from modules.ai_runtime.security import RuntimeFailure, encrypt_secret, endpoint_policy


def _entry(name, url, model_id, secret, adapter, *, stream=False):
    if not url and not model_id and not secret:
        return None
    if not (url and model_id and secret):
        raise RuntimeFailure("legacy_configuration_incomplete")
    base = url.rstrip("/").removesuffix("/chat/completions")
    host = urlsplit(base).hostname
    if not host:
        raise RuntimeFailure("address_not_approved")
    provider = Provider(id=name, name=name, url=base, adapter=adapter)
    try:
        endpoint_policy(provider)
    except RuntimeFailure:
        if stream:
            raise
        provider = provider.model_copy(update={"boundary": "approved_external"})
        endpoint_policy(provider)
    fingerprint = store.provider_fingerprint(provider)
    credential_id = uuid5(NAMESPACE_URL, f"ai-runtime-import:{name}:{fingerprint}")
    model = Model(
        id=name,
        name=model_id[:100],
        provider_id=name,
        upstream_id=model_id,
        credential_ids=(credential_id,),
        capabilities=("text", "json", "stream") if stream else ("text", "json"),
        parameters=Parameters(timeout_seconds=settings.AI_PROVIDER_TIMEOUT) if stream else Parameters(),
    )
    key_id, encrypted = encrypt_secret(str(credential_id), name, secret)
    return provider, model, (str(credential_id), name, fingerprint, key_id, encrypted)


def stage_legacy() -> str:
    with get_cursor() as cur:
        state = store.state(cur)
        if state["active_version"] or state["revision"] or state["draft"]["models"]:
            return "unchanged"
    primary = _entry(
        "legacy-primary", os.getenv("LLM_API_URL"), os.getenv("LLM_MODEL"), os.getenv("LLM_API_KEY"), "qwen_compatible"
    )
    backup = _entry(
        "legacy-backup",
        os.getenv("LLM_FALLBACK_URL"),
        os.getenv("LLM_FALLBACK_MODEL"),
        os.getenv("LLM_FALLBACK_KEY"),
        "openai",
    )
    evaluation = _entry(
        "legacy-evaluation",
        settings.AI_PROVIDER_BASE,
        settings.AI_PROVIDER_MODEL if settings.AI_PROVIDER_BASE else None,
        settings.AI_PROVIDER_KEY,
        "hermes",
        stream=True,
    )
    entries = [entry for entry in (primary, backup, evaluation) if entry]
    if not entries:
        raise RuntimeFailure("legacy_configuration_missing")
    configuration = Configuration(
        providers=tuple(item[0] for item in entries), models=tuple(item[1] for item in entries)
    )
    routing = {
        "intent_routing": [item[1].id for item in (primary, backup) if item],
        "recommendation_rerank": [item[1].id for item in (primary, backup) if item],
        "graph_analysis": [item[1].id for item in (primary, backup) if item and item[0].boundary == "internal"],
        "achievement_evaluation": [evaluation[1].id] if evaluation else [],
    }
    draft = configuration.model_dump(mode="json")
    with get_cursor(commit=True) as cur:
        state = store.state(cur, lock=True)
        if state["active_version"] or state["revision"] or state["draft"]["models"]:
            return "unchanged"
        for _, _, credential in entries:
            cur.execute(
                """INSERT INTO ai_runtime_credential(id, provider_id, provider_fingerprint, encryption_key_id,
                       encrypted_secret) VALUES (%s, %s, %s, %s, %s)""",
                credential,
            )
        cur.execute("UPDATE ai_runtime_configuration SET draft = %s, revision = 1 WHERE singleton", (Json(draft),))
    print("候选业务分配（检测通过并启用模型后保存）")
    for scene, targets in routing.items():
        if targets:
            print(scene, " ".join(targets))
    return "staged"


if __name__ == "__main__":
    try:
        print(f"AI_RUNTIME_LEGACY_IMPORT={stage_legacy()}")
    except Exception as exc:
        status = exc.category if isinstance(exc, RuntimeFailure) else type(exc).__name__
        print(f"AI_RUNTIME_LEGACY_IMPORT_FAILED={status}", file=sys.stderr)
        sys.exit(1)
