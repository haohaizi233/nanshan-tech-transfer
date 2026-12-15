"""生产安全数据库 Schema 版本启动门禁（Phase R-Final）。

确保生产/预发环境在启动安全服务前已完成 038 及前置关键迁移，
严禁因缺失字段或约束而自动降级到弱化认证或弱化幂等路径。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("nanshan.security.schema_gate")

REQUIRED_SECURITY_SCHEMA_VERSION = "040"
REQUIRED_APPLICATION_SCHEMA_VERSION = "061"

REQUIRED_SECURITY_COLUMNS: dict[str, tuple[str, ...]] = {
    "app_user": ("session_version",),
    "auth_session": ("sid", "auth_time"),
    "step_up_grant": ("session_id", "target_fingerprint"),
    "auth_challenge": (
        "send_state",
        "provider_name",
        "provider_config_id",
        "session_id",
        "session_version",
        "sub_purpose",
        "target_fingerprint",
        "source_contact_fingerprint",
        "send_owner",
        "send_claimed_at",
        "risk_sync_state",
        "risk_sync_target",
        "risk_sync_attempts",
        "risk_sync_next_retry_at",
        "risk_sync_last_error_code",
        "risk_sync_claimed_at",
        "risk_sync_updated_at",
    ),
    "security_delivery_request": (
        "channel",
        "purpose",
        "provider",
        "idempotency_scope",
        "idempotency_key",
        "request_hash",
        "idempotency_expires_at",
        "response_payload",
        "execution_owner",
        "execution_stage",
        "challenge_id",
        "idem_claimed_at",
        "stage_provenance",
    ),
}

REQUIRED_SECURITY_CONSTRAINTS: dict[str, tuple[str, ...]] = {
    "step_up_grant": ("chk_step_up_grant_email_target",),
    "auth_challenge": (
        "chk_auth_challenge_status",
        "chk_auth_challenge_send_state",
        "chk_auth_challenge_stepup_context",
        "chk_auth_challenge_risk_sync_state",
        "chk_auth_challenge_risk_sync_target",
        "ck_auth_challenge_registration_owner",
    ),
    "security_delivery_request": (
        "chk_sdr_execution_stage",
        "chk_sdr_stage_provenance",
    ),
}


REQUIRED_SECURITY_INDEXES: dict[str, tuple[str, ...]] = {
    "auth_challenge": ("uk_auth_challenge_active_registration_phone",),
}

REQUIRED_SECURITY_NULLABLE: dict[str, tuple[str, ...]] = {
    "auth_challenge": ("user_id",),
}

REQUIRED_APPLICATION_COLUMNS: dict[str, tuple[str, ...]] = {
    "capital_module_icon": ("module_key", "png"),
    "capital_institution_icon": ("institution_id", "png"),
    "ai_chat_turn": (
        "id",
        "user_id",
        "turn_id",
        "status",
        "user_message",
        "reply",
        "cards",
        "error_message",
        "error_code",
        "error_status",
        "completed_at",
        "recommendation_id",
        "runtime_config_version",
        "strategy_version",
        "scene",
    ),
    "ai_task": ("id", "task_type", "status", "runtime_config_version"),
    # 043_business_events
    "product_event": ("id", "event_name", "actor_user_id", "target_type", "target_id", "metadata", "created_at"),
    # 029_ai_chat_execution
    "ai_chat_worker": ("worker_id", "heartbeat_at", "agent_reachable", "capacity"),
    "ai_chat_execution_slot": ("slot_id", "execution_id", "lease_until"),
    # 044_content_governance（算法备案：内容生态治理）
    "content_sensitive_word": ("id", "word", "category", "level", "enabled", "created_at"),
    "content_moderation_record": (
        "id",
        "target_type",
        "decision",
        "matched_words",
        "engine_version",
        "created_at",
    ),
    "content_report": ("id", "target_type", "target_id", "reporter_user_id", "reason", "status", "created_at"),
    # 045_phase_p4_system_and_ai_ops + 046_phase_p4_r_runtime_integration
    "admin_role": ("code", "name", "permissions", "status"),
    "admin_user_role": ("user_id", "role_code", "data_scope", "status", "authorization_version"),
    "platform_config_version": ("id", "version_no", "status", "config_data"),
    "system_maintenance_notice": ("id", "title", "status"),
    "ai_strategy_version": ("id", "version_no", "name", "status", "params", "params_hash"),
    "ai_taxonomy_term": ("id", "standard_term", "category", "relation_type", "enabled"),
    "ai_recommendation_feedback": (
        "id",
        "turn_id",
        "recommendation_id",
        "user_id",
        "feedback_type",
        "status",
        "revision",
    ),
    "ai_eval_sample": ("id", "dataset_version", "query_summary", "relevance_grade"),
    "ai_lab_run": ("id", "run_type", "query_text", "created_at"),
    "ai_taxonomy_version": ("id", "version_no", "status", "terms_snapshot", "content_hash"),
    "ai_llm_usage_event": (
        "id",
        "llm_call_id",
        "usage_source",
        "status",
        "request_id",
        "error_category",
        "runtime_config_version",
        "logical_call_id",
        "provider_id",
        "model_id",
        "credential_version_id",
        "attempt_index",
        "fallback_reason",
        "first_token_latency_ms",
    ),
    "ai_runtime_version": ("id", "schema_version", "content", "content_hash", "published_at", "rollback_of"),
    "ai_runtime_configuration": ("singleton", "active_version", "revision", "draft", "verified"),
    "ai_runtime_credential": (
        "id",
        "provider_id",
        "provider_fingerprint",
        "encryption_key_id",
        "encrypted_secret",
        "revoked_at",
        "invalidated_at",
    ),
    "ai_runtime_instance": ("id", "role", "pid", "applied_version", "synced_at", "last_error", "heartbeat_at"),
    "ai_runtime_breaker": ("target", "retry_at", "probe_id", "probe_until", "failures_window", "recovery_streak"),
    "ai_runtime_lease": ("target", "id", "expires_at"),
    "ai_runtime_health_event": ("id", "model_id", "runtime_config_version", "event", "category", "occurred_at"),
    "ai_cooperation_attribution": ("id", "cooperation_id", "recommendation_id", "user_id", "attribution_type"),
    "ai_recommendation_impression": ("id", "recommendation_id", "user_id", "target_type", "target_id"),
    # 047_phase_p4_r2_runtime_closure（Step-up 请求摘要与授权版本绑定）
    "step_up_grant": ("request_digest", "authorization_version"),
}

# 应用层关键约束：(约束名, 约束类型 p=主键/u=唯一/c=检查, 检查定义须包含的词元)
REQUIRED_APPLICATION_CONSTRAINTS: dict[str, tuple[tuple[str, str, tuple[str, ...]], ...]] = {
    "ai_chat_turn": (
        ("uq_ai_chat_turn_user_turn", "u", ()),
        ("ck_ai_chat_turn_status", "c", ("running", "succeeded", "failed")),
    ),
    "ai_chat_worker": (("ai_chat_worker_pkey", "p", ("worker_id",)),),
    "ai_chat_execution_slot": (("ai_chat_execution_slot_pkey", "p", ("slot_id",)),),
}

# 应用层关键索引（须存在且有效）：索引名
REQUIRED_APPLICATION_INDEXES: dict[str, tuple[str, ...]] = {
    "product_event": ("idx_product_event_name_created_at", "idx_product_event_created_at"),
    "ai_llm_usage_event": ("ai_llm_usage_runtime_scene_idx",),
    "ai_runtime_instance": ("ai_runtime_instance_heartbeat_idx",),
    "ai_runtime_health_event": ("ai_runtime_health_event_at_idx",),
}


def check_required_security_schema(cur: Any = None) -> dict[str, Any]:
    """核验当前 PostgreSQL schema 是否具备 Phase R/P3-A (040) 所需列、约束、可空性与索引。"""
    from db import get_cursor

    def _inspect(db_cur: Any) -> dict[str, Any]:
        tables = sorted(
            set(REQUIRED_SECURITY_COLUMNS)
            | set(REQUIRED_SECURITY_CONSTRAINTS)
            | set(REQUIRED_SECURITY_INDEXES)
            | set(REQUIRED_SECURITY_NULLABLE)
        )
        db_cur.execute(
            """
            SELECT table_name, column_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = ANY(%s)
            """,
            (tables,),
        )
        present_cols: dict[str, set[str]] = {t: set() for t in tables}
        nullable_cols: dict[str, dict[str, bool]] = {t: {} for t in tables}
        for row in db_cur.fetchall() or []:
            if isinstance(row, dict):
                tname = str(row.get("table_name") or "")
                cname = str(row.get("column_name") or "")
                is_null = str(row.get("is_nullable") or "").upper() == "YES"
            else:
                tname, cname = str(row[0]), str(row[1])
                is_null = len(row) > 2 and str(row[2] or "").upper() == "YES"
            if tname in present_cols:
                present_cols[tname].add(cname)
                nullable_cols[tname][cname] = is_null

        missing_columns: list[str] = []
        for table, cols in REQUIRED_SECURITY_COLUMNS.items():
            existing = present_cols.get(table, set())
            for col in cols:
                if col not in existing:
                    missing_columns.append(f"{table}.{col}")

        for table, cols in REQUIRED_SECURITY_NULLABLE.items():
            for col in cols:
                if col in present_cols.get(table, set()) and not nullable_cols.get(table, {}).get(col, False):
                    missing_columns.append(f"{table}.{col}(NOT NULL)")

        db_cur.execute(
            """
            SELECT c.relname AS table_name, con.conname AS constraint_name
            FROM pg_constraint con
            JOIN pg_class c ON c.oid = con.conrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema()
              AND c.relname = ANY(%s)
            """,
            (tables,),
        )
        present_cons: dict[str, set[str]] = {t: set() for t in tables}
        for row in db_cur.fetchall() or []:
            if isinstance(row, dict):
                tname = str(row.get("table_name") or "")
                conname = str(row.get("constraint_name") or "")
            else:
                tname, conname = str(row[0]), str(row[1])
            if tname in present_cons:
                present_cons[tname].add(conname)

        missing_constraints: list[str] = []
        for table, cons in REQUIRED_SECURITY_CONSTRAINTS.items():
            existing_cons = present_cons.get(table, set())
            for con in cons:
                if con not in existing_cons:
                    missing_constraints.append(f"{table}.{con}")

        db_cur.execute(
            """
            SELECT tablename AS table_name, indexname AS index_name
            FROM pg_indexes
            WHERE schemaname = current_schema()
              AND tablename = ANY(%s)
            """,
            (sorted(REQUIRED_SECURITY_INDEXES),),
        )
        present_idxs: dict[str, set[str]] = {t: set() for t in REQUIRED_SECURITY_INDEXES}
        for row in db_cur.fetchall() or []:
            if isinstance(row, dict):
                tname = str(row.get("table_name") or "")
                iname = str(row.get("index_name") or "")
            else:
                tname, iname = str(row[0]), str(row[1])
            if tname in present_idxs:
                present_idxs[tname].add(iname)

        missing_indexes: list[str] = []
        for table, idxs in REQUIRED_SECURITY_INDEXES.items():
            existing_idxs = present_idxs.get(table, set())
            for idx in idxs:
                if idx not in existing_idxs:
                    missing_indexes.append(f"{table}.{idx}")

        ok = not missing_columns and not missing_constraints and not missing_indexes
        return {
            "ok": ok,
            "required_version": REQUIRED_SECURITY_SCHEMA_VERSION,
            "missing_columns": missing_columns,
            "missing_constraints": missing_constraints,
            "missing_indexes": missing_indexes,
        }

    if cur is not None:
        return _inspect(cur)
    with get_cursor() as db_cur:
        return _inspect(db_cur)


def check_required_application_schema(cur: Any = None) -> dict[str, Any]:
    """核验当前 PostgreSQL schema 是否具备应用层关键迁移 (044) 所需表、列、约束与索引。"""
    from db import get_cursor

    def _inspect(db_cur: Any) -> dict[str, Any]:
        tables = sorted(REQUIRED_APPLICATION_COLUMNS)
        db_cur.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = ANY(%s)
            """,
            (tables,),
        )
        present_cols: dict[str, set[str]] = {t: set() for t in tables}
        for row in db_cur.fetchall() or []:
            if isinstance(row, dict):
                tname = str(row.get("table_name") or "")
                cname = str(row.get("column_name") or "")
            else:
                tname, cname = str(row[0]), str(row[1])
            if tname in present_cols:
                present_cols[tname].add(cname)

        missing_columns: list[str] = []
        for table, cols in REQUIRED_APPLICATION_COLUMNS.items():
            existing = present_cols.get(table, set())
            for col in cols:
                if col not in existing:
                    missing_columns.append(f"{table}.{col}")

        # 约束：不只查名称——校验约束类型、检查定义词元、唯一/主键索引有效性
        missing_constraints: list[str] = []
        invalid_constraints: list[str] = []
        cons_tables = sorted(REQUIRED_APPLICATION_CONSTRAINTS)
        if cons_tables:
            db_cur.execute(
                """
                SELECT c.relname AS table_name, con.conname AS constraint_name, con.contype,
                       pg_get_constraintdef(con.oid) AS condef,
                       COALESCE(i.indisvalid, false) AS index_valid,
                       COALESCE(i.indisunique, false) AS index_unique
                FROM pg_constraint con
                JOIN pg_class c ON c.oid = con.conrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                LEFT JOIN pg_index i ON i.indexrelid = con.conindid
                WHERE n.nspname = current_schema()
                  AND c.relname = ANY(%s)
                """,
                (cons_tables,),
            )
            found: dict[tuple[str, str], tuple] = {}
            for row in db_cur.fetchall() or []:
                if isinstance(row, dict):
                    key = (str(row.get("table_name") or ""), str(row.get("constraint_name") or ""))
                    found[key] = (
                        str(row.get("contype") or ""),
                        str(row.get("condef") or ""),
                        bool(row.get("index_valid")),
                        bool(row.get("index_unique")),
                    )
                else:
                    found[(str(row[0]), str(row[1]))] = (str(row[2]), str(row[3]), bool(row[4]), bool(row[5]))
            for table, specs in REQUIRED_APPLICATION_CONSTRAINTS.items():
                for conname, contype, tokens in specs:
                    hit = found.get((table, conname))
                    if hit is None:
                        missing_constraints.append(f"{table}.{conname}")
                        continue
                    actual_type, condef, idx_valid, idx_unique = hit
                    if actual_type != contype:
                        invalid_constraints.append(f"{table}.{conname}(type={actual_type}!={contype})")
                        continue
                    if contype in ("u", "p") and not (idx_valid and idx_unique):
                        invalid_constraints.append(f"{table}.{conname}(unique_index_invalid)")
                    if tokens and any(tok.lower() not in condef.lower() for tok in tokens):
                        invalid_constraints.append(f"{table}.{conname}(definition_mismatch)")

        # 索引：存在且有效（indisvalid）
        missing_indexes: list[str] = []
        invalid_indexes: list[str] = []
        idx_tables = sorted(REQUIRED_APPLICATION_INDEXES)
        if idx_tables:
            db_cur.execute(
                """
                SELECT c.relname AS table_name, ic.relname AS index_name, i.indisvalid
                FROM pg_index i
                JOIN pg_class ic ON ic.oid = i.indexrelid
                JOIN pg_class c ON c.oid = i.indrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = current_schema()
                  AND c.relname = ANY(%s)
                """,
                (idx_tables,),
            )
            idx_found: dict[tuple[str, str], bool] = {}
            for row in db_cur.fetchall() or []:
                if isinstance(row, dict):
                    idx_found[(str(row.get("table_name") or ""), str(row.get("index_name") or ""))] = bool(
                        row.get("indisvalid")
                    )
                else:
                    idx_found[(str(row[0]), str(row[1]))] = bool(row[2])
            for table, names in REQUIRED_APPLICATION_INDEXES.items():
                for iname in names:
                    valid = idx_found.get((table, iname))
                    if valid is None:
                        missing_indexes.append(f"{table}.{iname}")
                    elif not valid:
                        invalid_indexes.append(f"{table}.{iname}")

        ok = (
            not missing_columns
            and not missing_constraints
            and not invalid_constraints
            and not missing_indexes
            and not invalid_indexes
        )
        return {
            "ok": ok,
            "required_version": REQUIRED_APPLICATION_SCHEMA_VERSION,
            "missing_columns": missing_columns,
            "missing_constraints": missing_constraints,
            "invalid_constraints": invalid_constraints,
            "missing_indexes": missing_indexes,
            "invalid_indexes": invalid_indexes,
        }

    if cur is not None:
        return _inspect(cur)
    with get_cursor() as db_cur:
        return _inspect(db_cur)


def read_actual_schema_version(cur: Any = None) -> str | None:
    """读取真实迁移台账（public.schema_migrations）的最新成功版本。

    无台账 / 无记录 / 查询失败一律返回 None——绝不伪造实际版本号（R7.2）。
    """
    from db import get_cursor

    def _read(db_cur: Any) -> str | None:
        try:
            # 两步查询：单条 SQL 中标量子查询引用不存在的表会在规划期报
            # UndefinedTable 并中止事务，污染调用方后续语句。
            db_cur.execute("SELECT to_regclass('public.schema_migrations') IS NOT NULL")
            row = db_cur.fetchone()
            if isinstance(row, dict):
                exists = bool(next(iter(row.values()))) if row else False
            else:
                exists = bool(row[0]) if row else False
            if not exists:
                return None
            db_cur.execute("SELECT MAX(version) FROM public.schema_migrations WHERE ok")
            row = db_cur.fetchone()
        except Exception:
            return None
        if not row:
            return None
        val = row.get("max") if isinstance(row, dict) else row[0]
        return str(val) if val else None

    if cur is not None:
        return _read(cur)
    try:
        with get_cursor() as db_cur:
            return _read(db_cur)
    except Exception:
        return None


def assert_required_application_schema(cur: Any = None) -> dict[str, Any]:
    try:
        result = check_required_application_schema(cur=cur)
    except Exception as exc:
        raise RuntimeError(
            f"Application schema gate failed (required={REQUIRED_APPLICATION_SCHEMA_VERSION}): {type(exc).__name__}"
        ) from exc
    if not result["ok"]:
        raise RuntimeError(
            f"Application schema version below required {REQUIRED_APPLICATION_SCHEMA_VERSION}: "
            f"missing_columns={result['missing_columns']}"
        )
    return result


def assert_required_security_schema(cur: Any = None) -> dict[str, Any]:
    """生产级启动门禁：数据库未完成 038 迁移或不可用时拒绝提供服务。"""
    try:
        result = check_required_security_schema(cur=cur)
    except Exception as exc:
        logger.error("安全 Schema 版本检查失败（数据库不可用）: %s", type(exc).__name__)
        raise RuntimeError(
            f"Security schema gate failed (required={REQUIRED_SECURITY_SCHEMA_VERSION}): {type(exc).__name__}"
        ) from exc

    if not result["ok"]:
        logger.error(
            "安全 Schema 版本不满足要求 (required=%s, missing_columns=%s, missing_constraints=%s)",
            REQUIRED_SECURITY_SCHEMA_VERSION,
            result["missing_columns"],
            result["missing_constraints"],
        )
        raise RuntimeError(
            f"Security schema version below required {REQUIRED_SECURITY_SCHEMA_VERSION}: "
            f"missing_columns={result['missing_columns']}, missing_constraints={result['missing_constraints']}"
        )
    return result
