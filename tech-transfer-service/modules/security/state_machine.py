"""Challenge 认证状态机与投递状态机显式转换、执行权门禁与数据库 CAS 原子更新。

原则：
1. 认证状态（status）与投递状态（send_state）严格分离，并满足联合状态约束；
2. 禁止任意逆向/跨态跳转（如 consumed -> pending、expired -> verified、cancelled -> pending）；
3. 获取外部发送执行权（`-> sending`）必须满足联合 CAS：
   `status = 'pending_send' AND expires_at > NOW() AND send_state = ANY(expected_states)`，
   且必须在数据库事务**提交成功**后方可执行真实外部发送；
4. 绝不通过 `SAVEPOINT` 回退忽略扩展列写入错误；
5. `send_state == 'unknown'` 时严禁重新生成新 OTP 或盲目重发。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.errors import bad_request

CHALLENGE_TERMINAL_STATES = frozenset({"consumed", "expired", "locked", "failed", "cancelled"})

ALLOWED_CHALLENGE_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending_send": frozenset({"pending", "failed", "cancelled", "expired"}),
    "pending": frozenset({"verified", "consumed", "expired", "locked", "failed", "cancelled"}),
    "verified": frozenset({"consumed", "expired", "cancelled"}),
    "consumed": frozenset(),
    "expired": frozenset(),
    "locked": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}

ALLOWED_SEND_STATE_TRANSITIONS: dict[str, frozenset[str]] = {
    "reserved": frozenset({"sending", "accepted", "rejected", "unknown"}),
    "sending": frozenset({"accepted", "rejected", "unknown"}),
    "unknown": frozenset({"accepted", "rejected", "delivered", "bounced", "delivery_failed"}),
    "accepted": frozenset({"delivered", "bounced", "delivery_failed"}),
    "rejected": frozenset(),
    "delivered": frozenset(),
    "bounced": frozenset(),
    "delivery_failed": frozenset(),
}


@dataclass(frozen=True)
class DeliveryTransitionResult:
    outcome: str  # "transitioned" | "already_target" | "conflict_or_disallowed" | "not_found" | "expired" | "owner_mismatch" | "database_error"
    current_status: str | None = None
    current_send_state: str | None = None
    updated: bool = False
    send_owner: str | None = None


def can_transition_challenge_status(current: str, target: str) -> bool:
    if current == target:
        return True
    allowed = ALLOWED_CHALLENGE_TRANSITIONS.get(current)
    return allowed is not None and target in allowed


def assert_challenge_transition(current: str, target: str) -> None:
    if not can_transition_challenge_status(current, target):
        raise bad_request("验证码状态不允许此操作")


def can_transition_send_state(current: str | None, target: str) -> bool:
    if current is None:
        return target in {"reserved", "sending", "accepted", "rejected", "unknown"}
    if current == target:
        return True
    allowed = ALLOWED_SEND_STATE_TRANSITIONS.get(current)
    return allowed is not None and target in allowed


def assert_send_state_transition(current: str | None, target: str) -> None:
    if not can_transition_send_state(current, target):
        raise ValueError(f"非法投递状态跳转: {current} -> {target}")


def can_verify_challenge(status: str, send_state: str | None = None) -> bool:
    """判定 Challenge 是否处于允许核验状态。

    `status` 必须为 `pending`，且当存在 `send_state` 时：
    - `accepted` / `delivered` / `unknown` / `None`（兼容存量无 send_state 记录）允许核验；
    - `rejected` / `delivery_failed` / `bounced` / `reserved` / `sending` 不允许核验。
    """
    if status != "pending":
        return False
    if send_state is None:
        return True
    return send_state in {"accepted", "delivered", "unknown"}


_RISK_SYNC_STATES = frozenset({"accepted", "rejected", "unknown", "delivered"})


class _AtomicClaimRollback(Exception):
    """用于双重执行权联合事务内部原子回滚的受控信号异常。"""

    def __init__(self, result: DeliveryTransitionResult) -> None:
        super().__init__(result.outcome)
        self.result = result


def _is_expired(value: Any) -> bool:
    if value is None:
        return False
    ts = value.timestamp() if isinstance(value, datetime) else float(value)
    return ts <= time.time()


def build_send_execution_guard(
    task_id: str | None,
    *,
    worker_owner: str | None = None,
    idempotency_claim: Any | None = None,
    lease_seconds: int | None = None,
) -> dict[str, Any] | None:
    """构造最终发送 CAS 的执行权守卫（R6.1：Worker 执行权与最终发送权原子合并）。

    无论是否存在 HTTP Idempotency-Key，最终发送权事务都必须同时满足：
    Worker Owner 合法 AND Delivery Task 状态合法 AND 任务未过期 AND
    Challenge 状态合法 AND 原子事务提交成功；
    已有 HTTP Idempotency Claim 时，再增加幂等键和阶段检查。
    不构造伪造幂等键；无任何执行权来源（无 Worker、无 Claim）时返回 None（沿用原语义）。
    """
    from config import settings
    from modules.security.idempotency import ACTIVE_IDEMPOTENCY_STATES

    claim = (
        idempotency_claim
        if idempotency_claim is not None and getattr(idempotency_claim, "active", False)
        else None
    )
    if worker_owner is None and claim is None:
        return None
    if lease_seconds is None:
        lease_seconds = max(60, int(getattr(settings, "IDEMPOTENCY_EXECUTION_OWNERSHIP_SECONDS", 600)))
    guard: dict[str, Any] = {
        "task_id": getattr(claim, "task_id", None) if claim is not None else task_id,
        "execution_owner": worker_owner or (getattr(claim, "execution_owner", None) if claim is not None else None),
        # Worker 领取的任务必须处于 processing；HTTP 幂等链路允许全部活跃态
        "task_states": ("processing",) if worker_owner is not None else tuple(ACTIVE_IDEMPOTENCY_STATES),
        "lease_seconds": lease_seconds,
    }
    if claim is not None:
        guard["idempotency_scope"] = getattr(claim, "scope", None)
        guard["idempotency_key"] = getattr(claim, "key", None)
        # 阶段检查：仅已取得发送执行权（send_claimed）或已进入 Provider 调用（provider_called）后允许落最终发送态
        guard["execution_stages"] = ("send_claimed", "provider_called")
    return guard


def transition_delivery_state(
    cur: Any,
    challenge_id: str,
    expected_states: tuple[str, ...],
    target_state: str,
    *,
    provider_ids: list[str] | tuple[str, ...] | None = None,
    provider_name: str | None = None,
    provider_config_id: str | None = None,
    provider_status: int | None = None,
    failure_reason: str | None = None,
    delivery_reason_code: str | None = None,
    challenge_status_on_failure: str | None = "failed",
    send_owner: str | None = None,
    expected_owner: str | None = None,
    require_pending_send: bool | None = None,
    require_not_expired: bool | None = None,
    record_risk_sync: bool = True,
    execution_guard: dict[str, Any] | None = None,
) -> DeliveryTransitionResult:
    """基于数据库真实当前状态的联合 CAS 原子投递状态转换。

    关键不变量：
    - 校验所有 `expected_states -> target_state` 均满足 `ALLOWED_SEND_STATE_TRANSITIONS`；
    - 当 `target_state == 'sending'` 时强制联合检查 `status = 'pending_send' AND expires_at > NOW()`；
    - 当提供 `expected_owner` 时严格校对 `send_owner`，防止迟到或无执行权 Worker 篡改状态；
    - 当 `target_state` 对应 Redis 风控协调态时，在同事务持久化 `risk_sync_state = 'sync_pending'`；
    - 绝不将 `consumed` / `expired` / `locked` / `failed` / `cancelled` 等终态恢复为 `pending`；
    - 精准区分 `not_found`、`expired`、`owner_mismatch`、`already_target` 与 `conflict_or_disallowed`。
    """
    if not expected_states:
        raise ValueError("expected_states 不能为空")
    for src in expected_states:
        assert_send_state_transition(src, target_state)

    must_pending_send = (target_state == "sending") if require_pending_send is None else bool(require_pending_send)
    must_not_expired = (target_state == "sending") if require_not_expired is None else bool(require_not_expired)

    has_provider_ids = provider_ids is not None
    pids_json = json.dumps(list(provider_ids or ()))
    fail_target = challenge_status_on_failure if target_state in {"rejected", "bounced", "delivery_failed"} else None
    reason_val = failure_reason[:64] if failure_reason else None
    deliv_code = delivery_reason_code[:32] if delivery_reason_code else None
    is_claim_sending = target_state == "sending"
    should_record_risk = bool(record_risk_sync and target_state in _RISK_SYNC_STATES)

    where_clauses = ["id = %s", "send_state = ANY(%s)"]
    params: list[Any] = [
        target_state,
        has_provider_ids,
        pids_json,
        provider_status,
        deliv_code,
        target_state,
        fail_target,
        fail_target,
        target_state,
        fail_target,
        fail_target,
        provider_name,
        provider_config_id,
        reason_val,
        send_owner,
        is_claim_sending,
        should_record_risk,
        should_record_risk,
        target_state,
        should_record_risk,
        should_record_risk,
        should_record_risk,
        should_record_risk,
        should_record_risk,
        challenge_id,
        list(expected_states),
    ]
    if must_pending_send:
        where_clauses.append("status = 'pending_send'")
    if must_not_expired:
        where_clauses.append("expires_at > NOW()")
    if expected_owner is not None:
        where_clauses.append("(send_owner = %s OR (send_state = 'reserved' AND send_owner IS NULL))")
        params.append(expected_owner)
    if execution_guard:
        # R6.1：把合法后台任务执行权（Owner/状态/租约/幂等键/阶段）并入最终发送权事务。
        # 同一条 UPDATE 内 EXISTS 联合谓词——任一条件不满足则整笔不提交（原子）。
        guard_lease = int(execution_guard.get("lease_seconds") or 0)
        guard_sql = (
            "EXISTS ("
            "SELECT 1 FROM security_delivery_request d WHERE d.id = %s AND d.state = ANY(%s) "
            "AND (%s::text IS NULL OR d.execution_owner = %s) "
            "AND (d.idempotency_expires_at IS NULL OR d.idempotency_expires_at > NOW()) "
            "AND (%s::int <= 0 OR COALESCE(d.claimed_at, d.idem_claimed_at, d.created_at) "
            "> NOW() - make_interval(secs => %s::double precision)) "
            "AND (%s::text IS NULL OR (d.idempotency_scope = %s AND d.idempotency_key = %s "
            "AND d.execution_stage = ANY(%s)))"
            ")"
        )
        guard_params = [
            execution_guard.get("task_id"),
            list(execution_guard.get("task_states") or ("processing",)),
            execution_guard.get("execution_owner"),
            execution_guard.get("execution_owner"),
            guard_lease,
            guard_lease,
            execution_guard.get("idempotency_scope"),
            execution_guard.get("idempotency_scope"),
            execution_guard.get("idempotency_key"),
            list(execution_guard.get("execution_stages") or ("send_claimed", "provider_called")),
        ]
        where_clauses.append(guard_sql)
        params.extend(guard_params)

    cur.execute(
        f"""
        UPDATE auth_challenge
        SET send_state = %s,
            provider_message_ids = CASE WHEN %s::boolean THEN %s::jsonb ELSE provider_message_ids END,
            delivery_status_code = COALESCE(%s, delivery_status_code),
            delivery_reason_code = COALESCE(%s, delivery_reason_code),
            status = CASE
                WHEN status = 'pending_send' AND %s IN ('accepted', 'unknown') THEN 'pending'
                WHEN status = 'pending_send' AND %s IS NOT NULL THEN %s
                WHEN status = 'pending' AND %s IN ('bounced', 'delivery_failed', 'rejected') AND %s IS NOT NULL THEN %s
                ELSE status
            END,
            provider_name = COALESCE(%s, provider_name),
            provider_config_id = COALESCE(%s, provider_config_id),
            delivery_failure_reason = COALESCE(%s, delivery_failure_reason),
            send_owner = COALESCE(%s, send_owner),
            send_claimed_at = CASE WHEN %s::boolean THEN COALESCE(send_claimed_at, NOW()) ELSE send_claimed_at END,
            risk_sync_state = CASE WHEN %s::boolean THEN 'sync_pending' ELSE risk_sync_state END,
            risk_sync_target = CASE WHEN %s::boolean THEN %s ELSE risk_sync_target END,
            risk_sync_attempts = CASE WHEN %s::boolean THEN 0 ELSE risk_sync_attempts END,
            risk_sync_next_retry_at = CASE WHEN %s::boolean THEN NULL ELSE risk_sync_next_retry_at END,
            risk_sync_last_error_code = CASE WHEN %s::boolean THEN NULL ELSE risk_sync_last_error_code END,
            risk_sync_claimed_at = CASE WHEN %s::boolean THEN NULL ELSE risk_sync_claimed_at END,
            risk_sync_updated_at = CASE WHEN %s::boolean THEN NOW() ELSE risk_sync_updated_at END
        WHERE {" AND ".join(where_clauses)}
        RETURNING status, send_state, send_owner
        """,
        tuple(params),
    )
    if cur.rowcount:
        updated_row = cur.fetchone()
        st = updated_row.get("status") if isinstance(updated_row, dict) else None
        ss = updated_row.get("send_state") if isinstance(updated_row, dict) else target_state
        owner_out = updated_row.get("send_owner") if isinstance(updated_row, dict) else send_owner
        return DeliveryTransitionResult(
            outcome="transitioned",
            current_status=st,
            current_send_state=ss or target_state,
            updated=True,
            send_owner=owner_out,
        )

    if execution_guard:
        # 执行权守卫未命中（任务状态/归属/租约/幂等键或阶段不满足）→ 如实拒绝，绝不落最终发送态；
        # 任务侧守卫成立而 Challenge 侧 CAS 未命中时，继续走下方 Challenge 侧原因分类。
        cur.execute("SELECT " + guard_sql + " AS guard_ok", tuple(guard_params))
        grow = cur.fetchone()
        guard_ok = (grow.get("guard_ok") if isinstance(grow, dict) else (grow[0] if grow else False)) or False
        if not guard_ok:
            return DeliveryTransitionResult(outcome="execution_right_lost", updated=False)

    cur.execute(
        "SELECT status, send_state, expires_at, send_owner FROM auth_challenge WHERE id = %s",
        (challenge_id,),
    )
    existing = cur.fetchone()
    if not existing:
        return DeliveryTransitionResult(outcome="not_found", updated=False)
    cur_status = existing.get("status") if isinstance(existing, dict) else None
    cur_send = existing.get("send_state") if isinstance(existing, dict) else None
    cur_owner = existing.get("send_owner") if isinstance(existing, dict) else None
    cur_expires = existing.get("expires_at") if isinstance(existing, dict) else None

    if expected_owner is not None and cur_owner is not None and cur_owner != expected_owner:
        return DeliveryTransitionResult(
            outcome="owner_mismatch",
            current_status=cur_status,
            current_send_state=cur_send,
            updated=False,
            send_owner=cur_owner,
        )
    if is_claim_sending and send_owner is not None and cur_send == "sending" and cur_owner not in (None, send_owner):
        return DeliveryTransitionResult(
            outcome="owner_mismatch",
            current_status=cur_status,
            current_send_state=cur_send,
            updated=False,
            send_owner=cur_owner,
        )
    if must_not_expired and _is_expired(cur_expires):
        return DeliveryTransitionResult(
            outcome="expired",
            current_status=cur_status,
            current_send_state=cur_send,
            updated=False,
            send_owner=cur_owner,
        )
    if cur_send == target_state:
        return DeliveryTransitionResult(
            outcome="already_target",
            current_status=cur_status,
            current_send_state=cur_send,
            updated=False,
            send_owner=cur_owner,
        )
    return DeliveryTransitionResult(
        outcome="conflict_or_disallowed",
        current_status=cur_status,
        current_send_state=cur_send,
        updated=False,
        send_owner=cur_owner,
    )


def claim_send_execution_right(
    challenge_id: str,
    *,
    send_owner: str,
    expected_states: tuple[str, ...] = ("reserved",),
    provider_name: str | None = None,
    provider_config_id: str | None = None,
    cursor_factory: Any = None,
    idempotency_claim: Any | None = None,
    idempotency_expected_stages: tuple[str, ...] = ("pre_provider",),
) -> DeliveryTransitionResult:
    """在单事务提交中原子取得双重发送执行权（幂等 send_claimed + auth_challenge sending）。

    全局锁顺序：security_delivery_request -> auth_challenge。
    当存在 active `idempotency_claim` 时：
    - 先严格校验 execution_owner / idempotency_scope / idempotency_key / 活跃态 / execution_stage，
      并将幂等记录推进至 `send_claimed` 且绑定 `challenge_id`；
    - 随后在同事务内联合 CAS 将 `auth_challenge` 从 `reserved -> sending`；
    - 任一前置条件或 CAS 失败均整笔事务原子回滚，绝不遗留半成功状态，也绝不进入外部 Provider。
    """
    from config import settings
    from db import get_cursor
    from modules.security.idempotency import ACTIVE_IDEMPOTENCY_STATES

    if not send_owner or not str(send_owner).strip():
        return DeliveryTransitionResult(outcome="owner_mismatch", updated=False)

    has_idem = bool(idempotency_claim is not None and getattr(idempotency_claim, "active", False))
    factory = cursor_factory or get_cursor
    ownership_seconds = max(60, int(settings.IDEMPOTENCY_EXECUTION_OWNERSHIP_SECONDS))

    try:
        with factory(commit=True) as cur:
            if has_idem:
                task_id = getattr(idempotency_claim, "task_id", None)
                exec_owner = getattr(idempotency_claim, "execution_owner", None)
                idem_scope = getattr(idempotency_claim, "scope", None)
                idem_key = getattr(idempotency_claim, "key", None)
                if not task_id or not exec_owner or not idem_scope or not idem_key:
                    return DeliveryTransitionResult(outcome="idempotency_conflict", updated=False)

                cur.execute(
                    """
                    UPDATE security_delivery_request
                    SET execution_stage = 'send_claimed',
                        challenge_id = COALESCE(%s::uuid, challenge_id)
                    WHERE id = %s
                      AND execution_owner = %s
                      AND idempotency_scope = %s
                      AND idempotency_key = %s
                      AND state = ANY(%s)
                      AND execution_stage = ANY(%s)
                      AND provider_called = false
                      AND (idem_claimed_at IS NULL OR idem_claimed_at > NOW() - make_interval(secs => %s))
                    RETURNING id
                    """,
                    (
                        challenge_id,
                        task_id,
                        exec_owner,
                        idem_scope,
                        idem_key,
                        list(ACTIVE_IDEMPOTENCY_STATES),
                        list(idempotency_expected_stages),
                        ownership_seconds,
                    ),
                )
                if cur.rowcount <= 0:
                    cur.execute(
                        """
                        SELECT state, execution_stage, execution_owner, idempotency_scope, idempotency_key
                        FROM security_delivery_request
                        WHERE id = %s
                        """,
                        (task_id,),
                    )
                    idem_row = cur.fetchone()
                    if not idem_row:
                        return DeliveryTransitionResult(outcome="idempotency_not_found", updated=False)
                    if idem_row.get("execution_owner") != exec_owner:
                        return DeliveryTransitionResult(
                            outcome="idempotency_owner_mismatch",
                            current_send_state=idem_row.get("execution_stage"),
                            updated=False,
                        )
                    return DeliveryTransitionResult(
                        outcome="idempotency_stage_conflict",
                        current_send_state=idem_row.get("execution_stage"),
                        updated=False,
                    )

            res = transition_delivery_state(
                cur,
                challenge_id,
                expected_states,
                "sending",
                provider_name=provider_name,
                provider_config_id=provider_config_id,
                send_owner=send_owner,
                require_pending_send=True,
                require_not_expired=True,
                record_risk_sync=False,
            )
            if has_idem and res.outcome != "transitioned":
                # 回滚本事务内对 security_delivery_request 的 send_claimed 更新
                raise _AtomicClaimRollback(res)
            return res
    except _AtomicClaimRollback as rollback_sig:
        return rollback_sig.result
