"""内容生态治理服务：自动审核 + 举报人工复核 + 后台查询。

设计约束：
1. 自动审核写入独立表 content_moderation_record，不污染 audit_log / product_event；
2. 审核失败（词库未迁移、DB 抖动）降级放行，不能因为治理链路拖垮业务写入；
3. 外部游标一律用 SAVEPOINT 隔离，审核记录写失败不会让业务事务 aborted；
4. 记录只保存命中词事实，不保存用户原文。
"""

from __future__ import annotations

import json
import time

from core.errors import bad_request, not_found
from db import get_cursor
from modules.audit.service import record as audit_record
from modules.moderation.keywords import decide, find_matches, load_words

ENGINE_VERSION = "keyword-rule-v1"

TARGET_TABLES = {
    "achievement": "achievement",
    "demand": "demand",
}

# 自动审核覆盖的 UGC 文本字段（成果/需求的标题与正文）
TEXT_FIELDS = {
    "achievement": (
        "title",
        "title_en",
        "tech_intro",
        "tech_route",
        "application_fields",
        "innovation_points",
        "maturity_desc",
        "source_org_name",
    ),
    "demand": (
        "title",
        "description",
        "deadline_desc",
        "region",
        "org_name_snapshot",
    ),
}

REPORT_REASONS = ("spam", "illegal", "infringement", "false_info", "harassment", "other")


def _page_args(args, default_size=20, max_size=100):
    try:
        page = max(1, int(args.get("page") or 1))
    except (ValueError, TypeError):
        page = 1
    try:
        page_size = max(1, min(max_size, int(args.get("pageSize") or default_size)))
    except (ValueError, TypeError):
        page_size = default_size
    return page, page_size


def _fallback(target_type, target_id, user_id, source, request_id, started) -> dict:
    return {
        "decision": "PASS",
        "matchedWords": [],
        "matchedCount": 0,
        "targetType": target_type,
        "targetId": target_id,
        "submitterUserId": user_id,
        "source": source,
        "engineVersion": ENGINE_VERSION,
        "latencyMs": int((time.monotonic() - started) * 1000),
        "requestId": request_id,
        "recordId": None,
        "degraded": True,
    }


def _insert_record(cur, payload: dict) -> int | None:
    cur.execute(
        """
        INSERT INTO content_moderation_record
            (target_type, target_id, submitter_user_id, source, stage, decision,
             matched_words, matched_count, engine_version, latency_ms, request_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            payload["targetType"],
            payload["targetId"],
            payload["submitterUserId"],
            payload["source"],
            "auto_keyword",
            payload["decision"],
            json.dumps(payload["matchedWords"], ensure_ascii=False),
            payload["matchedCount"],
            ENGINE_VERSION,
            payload["latencyMs"],
            payload["requestId"],
        ),
    )
    row = cur.fetchone()
    return row["id"] if row else None


def moderate_text(
    text,
    *,
    target_type: str,
    target_id=None,
    user_id=None,
    request_id=None,
    source: str = "content_submit",
    cur=None,
) -> dict:
    """执行一次关键词自动审核并留痕。返回 decision = PASS / REVIEW / BLOCK。"""
    started = time.monotonic()
    matches = []
    decision = "PASS"

    def evaluate(c):
        nonlocal matches, decision
        words = load_words(cur=c)
        matches = find_matches(text or "", words)
        decision = decide(matches)
        payload = {
            "decision": decision,
            "matchedWords": matches,
            "matchedCount": len(matches),
            "targetType": target_type,
            "targetId": target_id,
            "submitterUserId": user_id,
            "source": source,
            "engineVersion": ENGINE_VERSION,
            "latencyMs": int((time.monotonic() - started) * 1000),
            "requestId": request_id,
            "recordId": None,
            "degraded": False,
        }
        payload["recordId"] = _insert_record(c, payload)
        return payload

    if cur is not None:
        # 治理链路失败不能让业务事务进入 aborted 状态
        cur.execute("SAVEPOINT content_moderation")
        try:
            result = evaluate(cur)
            cur.execute("RELEASE SAVEPOINT content_moderation")
            return result
        except Exception as exc:
            cur.execute("ROLLBACK TO SAVEPOINT content_moderation")
            cur.execute("RELEASE SAVEPOINT content_moderation")
            print(f"[moderation] degraded (external cursor): {exc}")
            return _fallback(target_type, target_id, user_id, source, request_id, started)

    try:
        with get_cursor(commit=True) as own:
            return evaluate(own)
    except Exception as exc:
        print(f"[moderation] degraded: {exc}")
        return _fallback(target_type, target_id, user_id, source, request_id, started)


def moderate_fields(
    fields: dict,
    target_type: str,
    *,
    target_id=None,
    user_id=None,
    request_id=None,
    source: str = "content_submit",
    cur=None,
) -> dict:
    """从业务字段中抽取可审核文本后执行自动审核。"""
    names = TEXT_FIELDS.get(target_type, ())
    parts = []
    for name in names:
        value = (fields or {}).get(name)
        if value is None or value == "":
            continue
        parts.append(json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value))
    return moderate_text(
        "\n".join(parts),
        target_type=target_type,
        target_id=target_id,
        user_id=user_id,
        request_id=request_id,
        source=source,
        cur=cur,
    )


def assert_allowed(result: dict, *, source: str = "内容") -> dict:
    """BLOCK 命中直接拒绝写入；REVIEW 放行但转人工队列（后台可见）。"""
    if result.get("decision") == "BLOCK":
        raise bad_request(
            f"{source}包含违规关键词（命中 {result.get('matchedCount', 0)} 处），请修改后重试",
            details={"matchedCount": result.get("matchedCount", 0)},
        )
    return result


# ── 后台：自动审核记录 ───────────────────────────────────────


def list_moderation_records(args) -> dict:
    page, page_size = _page_args(args)
    where = ["1=1"]
    params = []
    decision = (args.get("decision") or "").strip().upper()
    if decision:
        where.append("decision = %s")
        params.append(decision)
    target_type = (args.get("targetType") or "").strip()
    if target_type:
        where.append("target_type = %s")
        params.append(target_type)
    where_sql = " WHERE " + " AND ".join(where)

    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM content_moderation_record" + where_sql, params)
        total = int(cur.fetchone()["c"])
        cur.execute(
            "SELECT * FROM content_moderation_record" + where_sql
            + " ORDER BY id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = cur.fetchall() or []

    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
        "list": [
            {
                "id": r["id"],
                "targetType": r["target_type"],
                "targetId": r["target_id"],
                "submitterUserId": r["submitter_user_id"],
                "source": r["source"],
                "decision": r["decision"],
                "matchedWords": r["matched_words"],
                "matchedCount": r["matched_count"],
                "engineVersion": r["engine_version"],
                "latencyMs": r["latency_ms"],
                "requestId": r["request_id"],
                "createdAt": r["created_at"].isoformat(),
            }
            for r in rows
        ],
    }


def moderation_summary() -> dict:
    """治理看板汇总：自动审核分布 + 待处理举报 + 生效词库规模。"""
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE decision = 'PASS') AS pass_count,
                COUNT(*) FILTER (WHERE decision = 'REVIEW') AS review_count,
                COUNT(*) FILTER (WHERE decision = 'BLOCK') AS block_count,
                COUNT(*) AS total
            FROM content_moderation_record
            WHERE created_at >= NOW() - INTERVAL '30 days'
            """
        )
        m = cur.fetchone() or {}
        cur.execute(
            "SELECT COUNT(*) AS c FROM content_report WHERE status = 'PENDING'"
        )
        pending = int(cur.fetchone()["c"])
        cur.execute("SELECT COUNT(*) AS c FROM content_sensitive_word WHERE enabled = TRUE")
        words = int(cur.fetchone()["c"])
    return {
        "passCount": int(m.get("pass_count") or 0),
        "reviewCount": int(m.get("review_count") or 0),
        "blockCount": int(m.get("block_count") or 0),
        "total": int(m.get("total") or 0),
        "pendingReports": pending,
        "activeWords": words,
    }


# ── 后台：关键词库 ───────────────────────────────────────────


def list_sensitive_words(args) -> dict:
    page, page_size = _page_args(args)
    keyword = (args.get("keyword") or "").strip()
    where = " WHERE word ILIKE %s" if keyword else ""
    params = [f"%{keyword}%"] if keyword else []
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM content_sensitive_word" + where, params)
        total = int(cur.fetchone()["c"])
        cur.execute(
            "SELECT * FROM content_sensitive_word" + where
            + " ORDER BY id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = cur.fetchall() or []
    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
        "list": [
            {
                "id": r["id"],
                "word": r["word"],
                "category": r["category"],
                "level": r["level"],
                "enabled": r["enabled"],
                "createdAt": r["created_at"].isoformat(),
                "updatedAt": r["updated_at"].isoformat(),
            }
            for r in rows
        ],
    }


def add_sensitive_word(admin: dict, body: dict, request_id=None) -> dict:
    word = str(body.get("word") or "").strip()
    if not word or len(word) > 128:
        raise bad_request("关键词长度须为 1-128 字符")
    level = str(body.get("level") or "REVIEW").upper()
    if level not in ("BLOCK", "REVIEW"):
        raise bad_request("level 仅支持 BLOCK / REVIEW")
    category = str(body.get("category") or "other")[:32]
    with get_cursor(commit=True) as cur:
        try:
            cur.execute(
                "INSERT INTO content_sensitive_word (word, category, level, created_by_user_id) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (word, category, level, admin.get("userId")),
            )
        except Exception as exc:
            # 唯一键冲突转成可读错误（psycopg2 的 UniqueViolation 不在此处强依赖）
            if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                raise bad_request("该关键词已存在")
            raise
        word_id = cur.fetchone()["id"]
        audit_record(
            "content.word.created",
            "content_sensitive_word",
            resource_id=word_id,
            actor_user_id=admin.get("userId"),
            actor_user_no=admin.get("userNo"),
            details={"word": word, "category": category, "level": level},
            request_id=request_id,
            cur=cur,
        )
    return {"id": word_id, "word": word, "category": category, "level": level, "enabled": True}


def update_sensitive_word(admin: dict, word_id: int, body: dict, request_id=None) -> dict:
    allowed = {"word", "category", "level", "enabled"}
    patch = {k: v for k, v in body.items() if k in allowed}
    if not patch:
        raise bad_request("没有可更新的字段")
    if "level" in patch:
        patch["level"] = str(patch["level"]).upper()
        if patch["level"] not in ("BLOCK", "REVIEW"):
            raise bad_request("level 仅支持 BLOCK / REVIEW")
    if "enabled" in patch:
        patch["enabled"] = bool(patch["enabled"])
    if "word" in patch:
        patch["word"] = str(patch["word"] or "").strip()
        if not patch["word"] or len(patch["word"]) > 128:
            raise bad_request("关键词长度须为 1-128 字符")
    columns = {"word": "word", "category": "category", "level": "level", "enabled": "enabled"}
    sets = ", ".join(f"{columns[k]} = %s" for k in patch) + ", updated_at = NOW()"
    with get_cursor(commit=True) as cur:
        cur.execute(
            f"UPDATE content_sensitive_word SET {sets} WHERE id = %s",
            list(patch.values()) + [word_id],
        )
        if cur.rowcount == 0:
            raise not_found("关键词不存在")
        audit_record(
            "content.word.updated",
            "content_sensitive_word",
            resource_id=word_id,
            actor_user_id=admin.get("userId"),
            actor_user_no=admin.get("userNo"),
            details={"fields": sorted(patch.keys())},
            request_id=request_id,
            cur=cur,
        )
    return {"id": word_id, **patch}


def delete_sensitive_word(admin: dict, word_id: int, request_id=None) -> dict:
    with get_cursor(commit=True) as cur:
        cur.execute("DELETE FROM content_sensitive_word WHERE id = %s", (word_id,))
        if cur.rowcount == 0:
            raise not_found("关键词不存在")
        audit_record(
            "content.word.deleted",
            "content_sensitive_word",
            resource_id=word_id,
            actor_user_id=admin.get("userId"),
            actor_user_no=admin.get("userNo"),
            request_id=request_id,
            cur=cur,
        )
    return {"id": word_id}


# ── 举报 ─────────────────────────────────────────────────────


def _assert_target_exists(cur, target_type: str, target_id: int):
    if target_type not in TARGET_TABLES:
        raise bad_request("targetType 仅支持 achievement / demand")
    cur.execute(
        f"SELECT id FROM {TARGET_TABLES[target_type]} WHERE id = %s AND deleted_at IS NULL",
        (target_id,),
    )
    if not cur.fetchone():
        raise not_found("举报对象不存在")


def create_report(user: dict, body: dict, request_id=None) -> dict:
    target_type = str(body.get("targetType") or "").strip()
    target_id = body.get("targetId")
    reason = str(body.get("reason") or "").strip()
    detail = str(body.get("detail") or "").strip()[:1000]
    if not isinstance(target_id, int) or target_id < 1:
        raise bad_request("targetId 必须是正整数")
    if reason not in REPORT_REASONS:
        raise bad_request("举报原因不合法")
    if not detail:
        raise bad_request("请填写举报说明")

    with get_cursor(commit=True) as cur:
        _assert_target_exists(cur, target_type, target_id)
        cur.execute(
            """
            INSERT INTO content_report (target_type, target_id, reporter_user_id, reason, detail)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
            """,
            (target_type, target_id, user.get("userId"), reason, detail),
        )
        report_id = cur.fetchone()["id"]
        audit_record(
            "content.report.created",
            "content_report",
            resource_id=report_id,
            actor_user_id=user.get("userId"),
            actor_user_no=user.get("userNo"),
            details={"targetType": target_type, "reason": reason},
            request_id=request_id,
            cur=cur,
        )
    return {"reportId": report_id, "status": "PENDING"}


def _report_item(r) -> dict:
    return {
        "id": r["id"],
        "targetType": r["target_type"],
        "targetId": r["target_id"],
        "reporterUserId": r["reporter_user_id"],
        "reason": r["reason"],
        "detail": r["detail"],
        "status": r["status"],
        "handlerUserId": r["handler_user_id"],
        "handleNote": r["handle_note"],
        "handledAt": r["handled_at"].isoformat() if r["handled_at"] else None,
        "createdAt": r["created_at"].isoformat(),
    }


def list_my_reports(user_id, args) -> dict:
    page, page_size = _page_args(args, default_size=10, max_size=50)
    with get_cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS c FROM content_report WHERE reporter_user_id = %s",
            (user_id,),
        )
        total = int(cur.fetchone()["c"])
        cur.execute(
            "SELECT * FROM content_report WHERE reporter_user_id = %s "
            "ORDER BY id DESC LIMIT %s OFFSET %s",
            (user_id, page_size, (page - 1) * page_size),
        )
        rows = cur.fetchall() or []
    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
        "list": [_report_item(r) for r in rows],
    }


def list_reports(args) -> dict:
    page, page_size = _page_args(args)
    where = ["1=1"]
    params = []
    status = (args.get("status") or "").strip().upper()
    if status:
        where.append("status = %s")
        params.append(status)
    target_type = (args.get("targetType") or "").strip()
    if target_type:
        where.append("target_type = %s")
        params.append(target_type)
    where_sql = " WHERE " + " AND ".join(where)
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM content_report" + where_sql, params)
        total = int(cur.fetchone()["c"])
        cur.execute(
            "SELECT * FROM content_report" + where_sql + " ORDER BY id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = cur.fetchall() or []
    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
        "list": [_report_item(r) for r in rows],
    }


def handle_report(admin: dict, report_id: int, body: dict, request_id=None) -> dict:
    """人工复核：accept=举报成立，reject=举报不成立。处置与审计同事务。"""
    action = str(body.get("action") or "").strip().lower()
    if action not in ("accept", "reject"):
        raise bad_request("action 仅支持 accept / reject")
    note = str(body.get("note") or "").strip()[:1000]
    if not note:
        raise bad_request("请填写复核结论")
    status = "ACCEPTED" if action == "accept" else "REJECTED"
    with get_cursor(commit=True) as cur:
        cur.execute(
            "UPDATE content_report SET status = %s, handler_user_id = %s, handle_note = %s, "
            "handled_at = NOW() WHERE id = %s AND status = 'PENDING'",
            (status, admin.get("userId"), note, report_id),
        )
        if cur.rowcount == 0:
            cur.execute("SELECT id FROM content_report WHERE id = %s", (report_id,))
            if not cur.fetchone():
                raise not_found("举报记录不存在")
            raise bad_request("该举报已处理，请勿重复提交")
        audit_record(
            f"content.report.{action}",
            "content_report",
            resource_id=report_id,
            actor_user_id=admin.get("userId"),
            actor_user_no=admin.get("userNo"),
            details={"status": status, "note": note},
            request_id=request_id,
            cur=cur,
        )
    return {"id": report_id, "status": status, "handleNote": note}
