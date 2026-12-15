"""Transactional governance storage and credential dispatch fencing."""

from __future__ import annotations

from uuid import uuid4

from psycopg2.extras import Json

from db import get_cursor
from modules.ai_runtime.schema import SCHEMA_VERSION, Configuration, SceneRoute, content_hash
from modules.ai_runtime.security import RuntimeFailure, decrypt_secret, endpoint_policy


def state(cur, *, lock: bool = False) -> dict:
    sql = "SELECT active_version, revision, draft, verified FROM ai_runtime_configuration WHERE singleton"
    cur.execute(sql + (" FOR UPDATE" if lock else ""))
    return dict(cur.fetchone())


def active_version(cur=None) -> int | None:
    query = "SELECT active_version FROM ai_runtime_configuration WHERE singleton"
    if cur is not None:
        cur.execute(query)
        return cur.fetchone()["active_version"]
    with get_cursor() as cursor:
        return active_version(cursor)


def version(version_id: int) -> dict:
    with get_cursor() as cur:
        cur.execute(
            "SELECT id, schema_version, content, content_hash, rollback_of FROM ai_runtime_version WHERE id = %s",
            (version_id,),
        )
        row = cur.fetchone()
    if not row:
        raise RuntimeFailure("configuration_version_missing")
    return dict(row)


def insert_version(cur, config: Configuration, actor: int | None, *, rollback_of: int | None = None) -> tuple[int, str]:
    content = config.model_dump(mode="json")
    digest = content_hash(content)
    cur.execute(
        """INSERT INTO ai_runtime_version(schema_version, content, content_hash, published_by, rollback_of)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (SCHEMA_VERSION, Json(content), digest, actor, rollback_of),
    )
    version_id = cur.fetchone()["id"]
    cur.execute(
        """UPDATE ai_runtime_configuration SET active_version = %s, revision = revision + 1, draft = %s
           WHERE singleton""",
        (version_id, Json(content)),
    )
    return version_id, digest


def provider_fingerprint(provider) -> str:
    return content_hash(
        {
            "provider": provider.id,
            "url": provider.url.rstrip("/"),
            "boundary": provider.boundary,
            "adapter": provider.adapter,
        }
    )


def connection_fingerprint(model, provider) -> str:
    return content_hash(
        {
            "provider": provider_fingerprint(provider),
            "model": model.model_dump(mode="json", exclude={"name", "enabled"}),
        }
    )


def credential_row(cur, provider, credential_id, *, lock=False) -> dict:
    cur.execute(
        """SELECT * FROM ai_runtime_credential
           WHERE id = %s AND provider_id = %s AND provider_fingerprint = %s
             AND revoked_at IS NULL AND invalidated_at IS NULL"""
        + (" FOR SHARE" if lock else ""),
        (str(credential_id), provider.id, provider_fingerprint(provider)),
    )
    row = cur.fetchone()
    if not row:
        raise RuntimeFailure("credential_unavailable")
    return row


def validate_publish(cur, config: Configuration, verified: dict, *, require_proof: bool = True) -> None:
    for provider in config.providers:
        endpoint_policy(provider)
    providers = {provider.id: provider for provider in config.providers}
    for model in config.models:
        if not model.enabled or model.kind == "embedding":
            continue
        provider = providers[model.provider_id]
        if not provider.enabled or not model.credential_ids:
            raise RuntimeFailure("model_not_ready")
        for credential_id in model.credential_ids:
            credential_row(cur, provider, credential_id, lock=True)
        proof = verified.get(model.id) or {}
        if require_proof and (
            proof.get("fingerprint") != connection_fingerprint(model, provider)
            or not set(model.capabilities) <= set(proof.get("capabilities", []))
        ):
            raise RuntimeFailure("model_test_required")


def model_secret(provider, credential_id) -> str:
    with get_cursor() as cur:
        return decrypt_secret(credential_row(cur, provider, credential_id))


def invalidate_credential(credential_id) -> None:
    with get_cursor(commit=True) as cur:
        cur.execute("UPDATE ai_runtime_credential SET invalidated_at = now() WHERE id = %s", (str(credential_id),))


def permit(target: str, concurrency: int, ttl: float) -> tuple[str, bool]:
    lease_id = str(uuid4())
    with get_cursor(commit=True) as cur:
        cur.execute("INSERT INTO ai_runtime_breaker(target) VALUES (%s) ON CONFLICT DO NOTHING", (target,))
        cur.execute(
            """SELECT retry_at IS NOT NULL AS opened, retry_at > now() AS cooling,
                      probe_until > now() AS probing
               FROM ai_runtime_breaker WHERE target = %s FOR UPDATE""",
            (target,),
        )
        row = cur.fetchone()
        if row["cooling"] or (row["opened"] and row["probing"]):
            raise RuntimeFailure("circuit_open")
        cur.execute("DELETE FROM ai_runtime_lease WHERE target = %s AND expires_at <= now()", (target,))
        cur.execute("SELECT COUNT(*) AS n FROM ai_runtime_lease WHERE target = %s", (target,))
        if cur.fetchone()["n"] >= concurrency:
            raise RuntimeFailure("model_busy")
        cur.execute(
            "INSERT INTO ai_runtime_lease VALUES (%s, %s, now() + %s * interval '1 second')",
            (target, lease_id, ttl),
        )
        if row["opened"]:
            cur.execute(
                """UPDATE ai_runtime_breaker SET probe_id = %s, probe_until = now() + %s * interval '1 second'
                   WHERE target = %s""",
                (lease_id, ttl, target),
            )
    return lease_id, row["opened"]


def finish_permit(
    target: str,
    lease: str,
    probe: bool,
    outcome: str,
    threshold: int,
    cooldown: int,
    retry_after: int | None,
    route: SceneRoute | None = None,
    model_id: str | None = None,
    snapshot_id: int | None = None,
    reason: str | None = None,
) -> None:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM ai_runtime_breaker WHERE target = %s FOR UPDATE", (target,))
        row = cur.fetchone()
        cur.execute("DELETE FROM ai_runtime_lease WHERE target = %s AND id = %s", (target, lease))
        if not row or not cur.rowcount:
            return
        if (probe and str(row["probe_id"]) != lease) or (not probe and row["retry_at"] is not None):
            return
        failed = outcome == "failed"
        succeeded = outcome == "succeeded"
        failures = 0 if succeeded else row["failures"] + failed
        openings = row["openings"]
        recovery = row["recovery_streak"] + 1 if probe and succeeded else 0
        wait = 0
        event = None
        window = row["failures_window"]
        bad_rate = False
        if route and (failed or succeeded):
            window = [*window, failed][-route.failure_window :]
            bad_rate = (
                len(window) >= route.minimum_samples and sum(window) / len(window) >= route.failure_rate_threshold
            )
        if failed and (probe or failures >= threshold or bad_rate or retry_after):
            wait = retry_after or min(cooldown * 2 ** min(openings, 5), 3600)
            openings += 1
            event = "circuit_open"
        elif probe and not succeeded:
            wait = cooldown
        elif probe and route and recovery < route.recovery_successes:
            wait = 1
        elif probe and succeeded:
            openings = 0
            window = []
            event = "circuit_recovered"
        cur.execute(
            """UPDATE ai_runtime_breaker SET failures = %s, openings = %s, probe_id = NULL, probe_until = NULL,
                   retry_at = CASE WHEN %s > 0 THEN now() + %s * interval '1 second' ELSE NULL END,
                   failures_window = %s, recovery_streak = %s, updated_at = now()
               WHERE target = %s""",
            (failures, openings, wait, wait, window, recovery, target),
        )
        if event and model_id:
            cur.execute(
                """INSERT INTO ai_runtime_health_event(model_id, runtime_config_version, event, category)
                   VALUES (%s, %s, %s, %s)""",
                (model_id, snapshot_id, event, reason),
            )


def ensure_provider_available(provider_key: str) -> None:
    with get_cursor() as cur:
        cur.execute("SELECT 1 FROM ai_runtime_breaker WHERE target = %s AND retry_at > now()", (provider_key,))
        if cur.fetchone():
            raise RuntimeFailure("provider_cooldown")


def cool_provider(provider_key: str, seconds: int) -> None:
    with get_cursor(commit=True) as cur:
        cur.execute(
            """INSERT INTO ai_runtime_breaker(target, retry_at) VALUES (%s, now() + %s * interval '1 second')
               ON CONFLICT (target) DO UPDATE SET
                   retry_at = GREATEST(ai_runtime_breaker.retry_at, EXCLUDED.retry_at), updated_at = now()""",
            (provider_key, seconds),
        )
