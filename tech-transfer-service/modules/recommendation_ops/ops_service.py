"""AI 推荐运营中心扩展服务（Phase P4 Batch C/E/F）：
曝光与反馈采集、转化漏斗、策略版本治理、行业词库、推荐实验室（真实 PG 检索）、反馈复核与评测样本。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from fastapi import Request
from psycopg2.extras import Json

from core.errors import bad_request, conflict, not_found
from core.recommendation_attribution import (
    insert_card_impression,
    recommendation_cards,
    require_recommendation_card,
    resolve_recommendation,
)
from core.strategy_runtime import compute_params_hash
from db import get_cursor
from modules.ai.privacy_sanitize import sanitize_text
from modules.analytics.service import record_product_event
from modules.audit.service import record as audit_record
from modules.security.step_up import require_admin_step_up

if TYPE_CHECKING:
    from core.request_schemas import AiCardImpressionRequest

STRATEGY_PARAM_SPECS: list[dict[str, Any]] = [
    {
        "key": "titleWeight",
        "group": "召回策略",
        "label": "标题命中权重",
        "type": "int",
        "min": 1,
        "max": 20,
        "default": 5,
        "desc": "成果/需求标题命中词条的加权分值",
    },
    {
        "key": "bodyWeight",
        "group": "召回策略",
        "label": "正文命中权重",
        "type": "int",
        "min": 1,
        "max": 15,
        "default": 3,
        "desc": "摘要/技术简介命中词条的加权分值",
    },
    {
        "key": "originalTermMultiplier",
        "group": "召回策略",
        "label": "原始词乘数",
        "type": "int",
        "min": 1,
        "max": 5,
        "default": 3,
        "desc": "用户原始技术词的权重乘数",
    },
    {
        "key": "expandedTermMultiplier",
        "group": "召回策略",
        "label": "扩展词乘数",
        "type": "int",
        "min": 1,
        "max": 5,
        "default": 1,
        "desc": "同义词/行业扩展词的权重乘数",
    },
    {
        "key": "maxExpandedTerms",
        "group": "召回策略",
        "label": "最大扩展词数量",
        "type": "int",
        "min": 0,
        "max": 12,
        "default": 4,
        "desc": "单次查询最多注入的扩展词数量",
    },
    {
        "key": "candidateLimit",
        "group": "召回策略",
        "label": "候选池规模",
        "type": "int",
        "min": 5,
        "max": 50,
        "default": 20,
        "desc": "PostgreSQL 召回阶段进入重排的候选上限",
    },
    {
        "key": "defaultTopK",
        "group": "推荐输出",
        "label": "默认返回数量",
        "type": "int",
        "min": 1,
        "max": 10,
        "default": 5,
        "desc": "单轮默认返回的推荐卡片数量",
    },
    {
        "key": "maxTopK",
        "group": "推荐输出",
        "label": "最大返回数量",
        "type": "int",
        "min": 1,
        "max": 20,
        "default": 10,
        "desc": "单轮允许返回的最大推荐卡片数量",
    },
    {
        "key": "enableLlmRerank",
        "group": "降级与重排",
        "label": "启用 LLM 语义重排",
        "type": "bool",
        "default": True,
        "desc": "关闭或预算不足时自动走确定性规则排序",
    },
    {
        "key": "fallbackMode",
        "group": "降级与重排",
        "label": "降级排序策略",
        "type": "enum",
        "options": ["deterministic_score", "latest_published"],
        "default": "deterministic_score",
        "desc": "模型不可用时的确定性降级方式",
    },
    {
        "key": "retrievalEngine",
        "group": "混合检索",
        "label": "检索引擎版本",
        "type": "enum",
        "options": ["legacy", "hybrid_v1"],
        "default": "legacy",
        "desc": "选择传统词条检索（legacy）或四路混合 RRF 检索（hybrid_v1）",
    },
    {
        "key": "embeddingModel",
        "group": "混合检索",
        "label": "向量模型版本",
        "type": "string",
        "maxLen": 64,
        "default": "hash-ngram-v1",
        "desc": "语义向量召回与 pgvector 索引使用的模型标识",
    },
    {
        "key": "enableVectorChannel",
        "group": "混合检索",
        "label": "启用向量语义通道",
        "type": "bool",
        "default": True,
        "desc": "是否启用 pgvector / 语义向量召回通道",
    },
    {
        "key": "enableTrigramChannel",
        "group": "混合检索",
        "label": "启用字形模糊通道",
        "type": "bool",
        "default": True,
        "desc": "是否启用 trigram 字形相似召回通道",
    },
    {
        "key": "enableGraphChannel",
        "group": "混合检索",
        "label": "启用知识图谱通道",
        "type": "bool",
        "default": False,
        "desc": "是否启用知识图谱多跳增强召回通道（实验开关）",
    },
    {
        "key": "rrfK",
        "group": "混合检索",
        "label": "RRF 融合平滑常数 K",
        "type": "int",
        "min": 10,
        "max": 120,
        "default": 60,
        "desc": "Reciprocal Rank Fusion 公式平滑参数 k",
    },
]

STRATEGY_PARAM_MAP = {p["key"]: p for p in STRATEGY_PARAM_SPECS}

FEEDBACK_REASONS = {
    "irrelevant": "推荐结果不相关",
    "budget_mismatch": "预算不符合要求",
    "maturity_mismatch": "技术成熟度不符合要求",
    "region_or_org_mismatch": "地区或机构不符合要求",
    "info_error": "推荐信息错误",
    "duplicate": "重复推荐",
    "outdated": "推荐内容已过时",
    "other": "其他",
}


def validate_strategy_params(raw: Any) -> tuple[bool, list[str], dict[str, Any]]:
    if not isinstance(raw, dict):
        return False, ["策略参数必须为 JSON 对象"], {}
    errors: list[str] = []
    cleaned: dict[str, Any] = {}
    for key, spec in STRATEGY_PARAM_MAP.items():
        val = raw.get(key, spec["default"])
        t = spec["type"]
        if t == "int":
            try:
                num = int(val)
            except (TypeError, ValueError):
                errors.append(f"{spec['label']}必须为整数")
                continue
            if num < spec["min"] or num > spec["max"]:
                errors.append(f"{spec['label']}须在 {spec['min']}~{spec['max']} 之间")
                continue
            cleaned[key] = num
        elif t == "bool":
            cleaned[key] = bool(val)
        elif t == "enum":
            s = str(val or spec["default"]).strip()
            if s not in spec["options"]:
                errors.append(f"{spec['label']}不支持 {s}")
                continue
            cleaned[key] = s
        elif t == "string":
            s = str(val if val is not None else spec["default"]).strip()
            max_len = int(spec.get("maxLen", 64))
            if not s or len(s) > max_len:
                errors.append(f"{spec['label']}长度须在 1~{max_len} 之间")
                continue
            cleaned[key] = s
    if cleaned.get("defaultTopK", 5) > cleaned.get("maxTopK", 10):
        errors.append("默认返回数量不能大于最大返回数量")
    return len(errors) == 0, errors, cleaned


def _format_strategy(r: dict[str, Any]) -> dict[str, Any]:
    params = r.get("params") or {}
    valid, _, normalized = validate_strategy_params(params)
    return {
        "id": r["id"],
        "strategyId": r["id"],
        "versionNo": r["version_no"],
        "name": r["name"],
        "status": r["status"],
        "params": params,
        "paramsHash": compute_params_hash(normalized) if valid else None,
        "changeReason": r.get("change_reason") or "",
        "publishedAt": r["published_at"].isoformat() if hasattr(r.get("published_at"), "isoformat") else None,
        "createdAt": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else "",
    }


def list_strategies() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM ai_strategy_version ORDER BY id DESC")
        rows = [_format_strategy(r) for r in (cur.fetchall() or [])]
    return {"schema": STRATEGY_PARAM_SPECS, "list": rows, "total": len(rows)}


def create_strategy_draft(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    name = str(body.get("name") or "").strip()[:120]
    reason = str(body.get("changeReason") or "").strip()[:255]
    if not name:
        raise bad_request("策略名称不能为空")
    ok, errs, cleaned = validate_strategy_params(body.get("params") or {})
    if not ok:
        raise bad_request("；".join(errs))

    ver = f"v1.{datetime.now(UTC).strftime('%Y%m%d.%H%M%S.%f')}"
    with get_cursor(commit=True) as cur:
        cur.execute(
            """INSERT INTO ai_strategy_version (version_no, name, status, params, change_reason, created_by)
               VALUES (%s, %s, 'draft', %s, %s, %s) RETURNING *""",
            (ver, name, Json(cleaned), reason, actor["userId"]),
        )
        r = cur.fetchone()
        audit_record(
            "ai.strategy.create",
            "ai_strategy_version",
            resource_id=r["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"versionNo": ver, "name": name},
            request_id=request_id,
            cur=cur,
        )
    return _format_strategy(r)


def update_strategy_draft(actor: dict, strategy_id: int, body: dict, request_id: str | None = None) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s FOR UPDATE", (strategy_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("策略版本不存在")
        if row["status"] not in ("draft", "testing"):
            raise conflict("仅草稿或测试中的策略允许修改参数")
        name = str(body.get("name") or row["name"]).strip()[:120]
        reason = str(body.get("changeReason") if "changeReason" in body else row.get("change_reason") or "").strip()[
            :255
        ]
        ok, errs, cleaned = validate_strategy_params(body.get("params") or row.get("params"))
        if not ok:
            raise bad_request("；".join(errs))
        cur.execute(
            """UPDATE ai_strategy_version
               SET name = %s, params = %s, change_reason = %s, updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (name, Json(cleaned), reason, strategy_id),
        )
        updated = cur.fetchone()
    return _format_strategy(updated)


def validate_strategy(strategy_id: int) -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s", (strategy_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("策略版本不存在")
    ok, errs, cleaned = validate_strategy_params(row.get("params") or {})
    return {"id": strategy_id, "valid": ok, "errors": errs, "normalizedParams": cleaned}


def publish_strategy(
    actor: dict,
    strategy_id: int,
    reason: str = "",
    request_id: str | None = None,
    request: Request | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nanshan:ai:strategy_publish'))")
        cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s FOR UPDATE", (strategy_id,))
        target = cur.fetchone()
        if not target:
            raise not_found("策略版本不存在")
        if target["status"] == "published":
            return _format_strategy(target)

        expected_active = str((body or {}).get("expectedActiveVersion") or "").strip()
        cur.execute("SELECT version_no FROM ai_strategy_version WHERE status = 'published' LIMIT 1")
        cur_pub = cur.fetchone()
        active_version = cur_pub["version_no"] if cur_pub else ""
        if active_version != expected_active:
            raise conflict("当前生效策略版本已发生变化，请刷新后重试")

        ok, errs, cleaned_params = validate_strategy_params(target.get("params") or {})
        if not ok:
            raise bad_request("策略参数校验未通过：" + "；".join(errs))
        params_hash = compute_params_hash(cleaned_params)

        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nanshan:ai:taxonomy_publish'))")
        cur.execute("SELECT version_no, content_hash FROM ai_taxonomy_version WHERE status = 'published'")
        taxonomy = cur.fetchone()
        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_ai_strategy_publish",
            target_resource=strategy_id,
            body=body,
            operation_context={
                "activeVersion": active_version,
                "paramsHash": params_hash,
                "taxonomy": dict(taxonomy) if taxonomy else None,
                "evaluationEvidence": target.get("eval_evidence"),
            },
        )

        cur.execute("UPDATE ai_strategy_version SET status = 'retired', updated_at = NOW() WHERE status = 'published'")
        cur.execute(
            """UPDATE ai_strategy_version
               SET status = 'published',
                   params_hash = %s,
                   change_reason = COALESCE(NULLIF(%s, ''), change_reason),
                   published_by = %s, published_at = NOW(), updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (params_hash, reason[:255], actor["userId"], strategy_id),
        )
        published = cur.fetchone()
        audit_record(
            "ai.strategy.publish",
            "ai_strategy_version",
            resource_id=strategy_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "versionNo": published["version_no"],
                "paramsHash": params_hash,
                "reason": reason[:200],
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return _format_strategy(published)


def rollback_strategy(
    actor: dict,
    strategy_id: int,
    reason: str = "",
    request_id: str | None = None,
    request: Request | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nanshan:ai:strategy_publish'))")
        cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s FOR UPDATE", (strategy_id,))
        target = cur.fetchone()
        if not target:
            raise not_found("历史策略版本不存在")
        if target["status"] in ("draft", "rejected"):
            raise bad_request("不能回滚到草稿或已驳回的策略")

        cur.execute("SELECT version_no FROM ai_strategy_version WHERE status = 'published'")
        active = cur.fetchone()
        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_ai_strategy_rollback",
            target_resource=strategy_id,
            body=body,
            operation_context={
                "targetVersion": target["version_no"],
                "targetParams": target.get("params"),
                "evaluationEvidence": target.get("eval_evidence"),
                "activeVersion": active["version_no"] if active else None,
            },
        )

        cur.execute("UPDATE ai_strategy_version SET status = 'retired', updated_at = NOW() WHERE status = 'published'")
        cur.execute(
            """UPDATE ai_strategy_version
               SET status = 'published', published_by = %s, published_at = NOW(), updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (actor["userId"], strategy_id),
        )
        restored = cur.fetchone()
        audit_record(
            "ai.strategy.rollback",
            "ai_strategy_version",
            resource_id=strategy_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "versionNo": restored["version_no"],
                "reason": reason[:200],
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return _format_strategy(restored)


# ── 行业术语词库 ──────────────────────────────────────────────


def _norm_terms(raw: Any) -> list[str]:
    if isinstance(raw, str):
        parts = [x.strip() for x in re.split(r"[,，、;；\n]+", raw) if x.strip()]
    elif isinstance(raw, list):
        parts = [str(x).strip() for x in raw if str(x).strip()]
    else:
        parts = []
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        key = p.lower()
        if key not in seen:
            seen.add(key)
            out.append(p[:64])
    return out[:20]


def _format_tax(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": r["id"],
        "standardTerm": r["standard_term"],
        "category": r["category"],
        "relationType": r["relation_type"],
        "synonyms": r.get("synonyms") or [],
        "relatedTerms": r.get("related_terms") or [],
        "enAbbr": r.get("en_abbr") or "",
        "enName": r.get("en_name") or "",
        "enabled": bool(r.get("enabled")),
        "updatedAt": r["updated_at"].isoformat() if hasattr(r.get("updated_at"), "isoformat") else "",
    }


def list_taxonomy(keyword: str = "") -> dict[str, Any]:
    kw = (keyword or "").strip()
    where = " WHERE (standard_term ILIKE %s OR category ILIKE %s OR en_abbr ILIKE %s)" if kw else ""
    params = [f"%{kw}%", f"%{kw}%", f"%{kw}%"] if kw else []
    with get_cursor() as cur:
        cur.execute("SELECT * FROM ai_taxonomy_term" + where + " ORDER BY id DESC LIMIT 200", params)
        rows = [_format_tax(r) for r in (cur.fetchall() or [])]
    return {"list": rows, "total": len(rows)}


def create_taxonomy(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    term = str(body.get("standardTerm") or "").strip()[:120]
    category = str(body.get("category") or "通用技术").strip()[:64]
    rel = str(body.get("relationType") or "synonym").strip()
    if not term:
        raise bad_request("标准术语不能为空")
    if rel not in ("synonym", "related", "hypernym", "hyponym", "abbr"):
        raise bad_request("关系类型不合法")

    synonyms = _norm_terms(body.get("synonyms"))
    related_terms = _norm_terms(body.get("relatedTerms"))
    en_abbr = str(body.get("enAbbr") or "").strip()[:64]
    en_name = str(body.get("enName") or "").strip()[:160]
    enabled = bool(body.get("enabled", True))

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT 1 FROM ai_taxonomy_term WHERE standard_term = %s AND category = %s", (term, category))
        if cur.fetchone():
            raise conflict("同行业分类下已存在相同标准术语")
        cur.execute(
            """INSERT INTO ai_taxonomy_term
               (standard_term, category, relation_type, synonyms, related_terms, en_abbr, en_name, enabled, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            (term, category, rel, Json(synonyms), Json(related_terms), en_abbr, en_name, enabled, actor["userId"]),
        )
        r = cur.fetchone()
        audit_record(
            "ai.taxonomy.create",
            "ai_taxonomy_term",
            resource_id=r["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"standardTerm": term, "category": category},
            request_id=request_id,
            cur=cur,
        )
    return _format_tax(r)


def update_taxonomy(actor: dict, term_id: int, body: dict, request_id: str | None = None) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM ai_taxonomy_term WHERE id = %s FOR UPDATE", (term_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("术语不存在")
        term = str(body.get("standardTerm") or row["standard_term"]).strip()[:120]
        category = str(body.get("category") or row["category"]).strip()[:64]
        rel = str(body.get("relationType") or row["relation_type"]).strip()
        synonyms = _norm_terms(body["synonyms"]) if "synonyms" in body else (row.get("synonyms") or [])
        related_terms = (
            _norm_terms(body["relatedTerms"]) if "relatedTerms" in body else (row.get("related_terms") or [])
        )
        en_abbr = str(body.get("enAbbr") if "enAbbr" in body else row.get("en_abbr") or "").strip()[:64]
        en_name = str(body.get("enName") if "enName" in body else row.get("en_name") or "").strip()[:160]
        enabled = bool(body["enabled"]) if "enabled" in body else bool(row.get("enabled"))

        cur.execute(
            """UPDATE ai_taxonomy_term
               SET standard_term = %s, category = %s, relation_type = %s,
                   synonyms = %s, related_terms = %s, en_abbr = %s, en_name = %s,
                   enabled = %s, updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (term, category, rel, Json(synonyms), Json(related_terms), en_abbr, en_name, enabled, term_id),
        )
        updated = cur.fetchone()
        audit_record(
            "ai.taxonomy.update",
            "ai_taxonomy_term",
            resource_id=term_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"standardTerm": term, "enabled": enabled},
            request_id=request_id,
            cur=cur,
        )
    return _format_tax(updated)


def delete_taxonomy(actor: dict, term_id: int, request_id: str | None = None) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("DELETE FROM ai_taxonomy_term WHERE id = %s RETURNING id, standard_term", (term_id,))
        r = cur.fetchone()
        if not r:
            raise not_found("术语不存在")
        audit_record(
            "ai.taxonomy.delete",
            "ai_taxonomy_term",
            resource_id=term_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"standardTerm": r["standard_term"]},
            request_id=request_id,
            cur=cur,
        )
    return {"id": term_id, "deleted": True}


def _taxonomy_snapshot_terms(cur: Any) -> list[dict[str, Any]]:
    cur.execute(
        """SELECT id, standard_term, category, relation_type, synonyms, related_terms, en_abbr, en_name
           FROM ai_taxonomy_term
           WHERE enabled = TRUE
           ORDER BY id ASC"""
    )
    return [
        {
            "id": r["id"],
            "standardTerm": r["standard_term"],
            "category": r["category"],
            "relationType": r["relation_type"],
            "synonyms": r.get("synonyms") or [],
            "relatedTerms": r.get("related_terms") or [],
            "enAbbr": r.get("en_abbr") or "",
            "enName": r.get("en_name") or "",
        }
        for r in (cur.fetchall() or [])
    ]


def _taxonomy_content_hash(terms: list[dict[str, Any]]) -> str:
    canonical = json.dumps(terms, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def list_taxonomy_versions() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT to_regclass('ai_taxonomy_version') AS rel")
        if not (cur.fetchone() or {}).get("rel"):
            return {"list": [], "publishedVersion": None}
        cur.execute(
            """SELECT v.id, v.version_no, v.status, v.change_reason, v.content_hash,
                      v.published_at, v.created_at,
                      jsonb_array_length(COALESCE(v.terms_snapshot, '[]'::jsonb)) AS term_count,
                      u.user_no AS published_by_no
               FROM ai_taxonomy_version v
               LEFT JOIN app_user u ON u.id = v.published_by
               ORDER BY v.id DESC
               LIMIT 30"""
        )
        rows = [
            {
                "id": r["id"],
                "versionNo": r["version_no"],
                "status": r["status"],
                "changeReason": r.get("change_reason") or "",
                "contentHash": r.get("content_hash") or "",
                "termCount": int(r.get("term_count") or 0),
                "publishedBy": r.get("published_by_no") or "",
                "publishedAt": r["published_at"].isoformat() if hasattr(r.get("published_at"), "isoformat") else None,
                "createdAt": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else None,
            }
            for r in (cur.fetchall() or [])
        ]
        pub = next((x for x in rows if x["status"] == "published"), None)
        return {"list": rows, "publishedVersion": pub}


def diff_taxonomy_draft_vs_published() -> dict[str, Any]:
    with get_cursor() as cur:
        draft_terms = _taxonomy_snapshot_terms(cur)
        draft_map = {t["standardTerm"]: t for t in draft_terms}
        pub_version = None
        pub_terms: list[dict[str, Any]] = []
        cur.execute("SELECT to_regclass('ai_taxonomy_version') AS rel")
        if (cur.fetchone() or {}).get("rel"):
            cur.execute(
                "SELECT version_no, terms_snapshot FROM ai_taxonomy_version WHERE status='published' ORDER BY id DESC LIMIT 1"
            )
            row = cur.fetchone()
            if row:
                pub_version = row["version_no"]
                raw = row.get("terms_snapshot") or []
                pub_terms = raw if isinstance(raw, list) else []
        pub_map = {str(t.get("standardTerm") or ""): t for t in pub_terms if isinstance(t, dict)}
        added = sorted(set(draft_map) - set(pub_map))
        removed = sorted(set(pub_map) - set(draft_map))
        modified = sorted(
            k
            for k in (set(draft_map) & set(pub_map))
            if json.dumps(draft_map[k], sort_keys=True, ensure_ascii=False)
            != json.dumps(pub_map[k], sort_keys=True, ensure_ascii=False)
        )
        return {
            "publishedVersion": pub_version,
            "draftContentHash": _taxonomy_content_hash(draft_terms),
            "draftCount": len(draft_terms),
            "publishedCount": len(pub_terms),
            "added": added,
            "removed": removed,
            "modified": modified,
            "hasChanges": bool(added or removed or modified),
        }


def publish_taxonomy_version(
    actor: dict,
    reason: str = "",
    request_id: str | None = None,
    *,
    expected_active_version: str | None = None,
    request: Request | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """发布不可变行业词库版本快照，供策略运行时对齐使用。"""
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nanshan:ai:taxonomy_publish'))")
        cur.execute("SELECT version_no FROM ai_taxonomy_version WHERE status = 'published' ORDER BY id DESC LIMIT 1")
        active_row = cur.fetchone()
        active_ver = str(active_row["version_no"]) if active_row else None
        if expected_active_version is not None and str(expected_active_version).strip() != (active_ver or ""):
            raise conflict("当前线上词库版本已变更，请刷新差异后再发布")

        cur.execute("LOCK TABLE ai_taxonomy_term IN SHARE MODE")
        terms = _taxonomy_snapshot_terms(cur)
        content_hash = _taxonomy_content_hash(terms)
        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_ai_taxonomy_publish",
            target_resource="taxonomy",
            body=body,
            operation_context={"activeVersion": active_ver, "contentHash": content_hash},
        )

        ver_no = f"tax-v{datetime.now(UTC).strftime('%Y%m%d.%H%M%S.%f')}"
        cur.execute("UPDATE ai_taxonomy_version SET status = 'retired', updated_at = NOW() WHERE status = 'published'")
        cur.execute(
            """INSERT INTO ai_taxonomy_version
               (version_no, status, terms_snapshot, content_hash, change_reason, created_by, published_by, published_at)
               VALUES (%s, 'published', %s, %s, %s, %s, %s, NOW())
               RETURNING id, version_no, content_hash, published_at""",
            (ver_no, Json(terms), content_hash, str(reason or "词库发布")[:255], actor["userId"], actor["userId"]),
        )
        row = cur.fetchone()
        audit_record(
            "ai.taxonomy.publish",
            "ai_taxonomy_version",
            resource_id=row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "versionNo": row["version_no"],
                "contentHash": row.get("content_hash"),
                "termCount": len(terms),
                "reason": str(reason or "")[:200],
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return {
        "id": row["id"],
        "versionNo": row["version_no"],
        "contentHash": row.get("content_hash"),
        "termCount": len(terms),
        "publishedAt": row["published_at"].isoformat() if hasattr(row.get("published_at"), "isoformat") else "",
    }


def rollback_taxonomy_version(
    actor: dict,
    version_id: int,
    reason: str = "",
    request_id: str | None = None,
    *,
    request: Request | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """回滚至指定历史词库版本快照。"""
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nanshan:ai:taxonomy_publish'))")
        cur.execute(
            "SELECT id, version_no, status, terms_snapshot, content_hash FROM ai_taxonomy_version WHERE id = %s",
            (version_id,),
        )
        target = cur.fetchone()
        if not target:
            raise not_found("目标词库版本不存在")
        cur.execute("SELECT version_no FROM ai_taxonomy_version WHERE status = 'published'")
        active = cur.fetchone()
        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_ai_taxonomy_rollback",
            target_resource=version_id,
            body=body,
            operation_context={
                "targetVersion": target["version_no"],
                "contentHash": _taxonomy_content_hash(target.get("terms_snapshot") or []),
                "activeVersion": active["version_no"] if active else None,
            },
        )
        cur.execute("UPDATE ai_taxonomy_version SET status = 'retired', updated_at = NOW() WHERE status = 'published'")
        cur.execute(
            """UPDATE ai_taxonomy_version
               SET status = 'published', published_by = %s, published_at = NOW(), updated_at = NOW()
               WHERE id = %s""",
            (actor["userId"], version_id),
        )
        audit_record(
            "ai.taxonomy.rollback",
            "ai_taxonomy_version",
            resource_id=version_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "versionNo": target["version_no"],
                "contentHash": target.get("content_hash"),
                "reason": str(reason or "")[:200],
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return {"id": target["id"], "versionNo": target["version_no"], "status": "published"}


def _expand_query_terms(query: str, max_expanded: int = 4) -> dict[str, Any]:
    raw_tokens = [t.strip() for t in re.split(r"[\s,，、;；/]+", query or "") if len(t.strip()) >= 2][:6]
    expanded: list[dict[str, Any]] = []
    seen = {t.lower() for t in raw_tokens}
    matched_rules: list[str] = []

    try:
        with get_cursor() as cur:
            cur.execute("SELECT * FROM ai_taxonomy_term WHERE enabled = TRUE")
            terms = cur.fetchall() or []
        q_lower = (query or "").lower()
        for t in terms:
            cand_pool = [t["standard_term"], *(t.get("synonyms") or [])]
            if t.get("en_abbr"):
                cand_pool.append(t["en_abbr"])
            if any(c.lower() in q_lower for c in cand_pool if c):
                matched_rules.append(f"{t['standard_term']} ({t['category']})")
                for ext in [
                    t["standard_term"],
                    *(t.get("synonyms") or []),
                    *(t.get("related_terms") or []),
                    t.get("en_abbr") or "",
                ]:
                    ext_s = str(ext).strip()
                    if ext_s and ext_s.lower() not in seen and len(expanded) < max_expanded:
                        seen.add(ext_s.lower())
                        expanded.append({"term": ext_s, "type": t["relation_type"]})
    except Exception:
        pass

    return {"original": raw_tokens, "expanded": expanded, "matchedRules": matched_rules}


def test_taxonomy_expansion(query: str, max_expanded: int = 4) -> dict[str, Any]:
    if not (query or "").strip():
        raise bad_request("请输入测试查询词")
    return _expand_query_terms(query, max_expanded=max(0, min(12, int(max_expanded or 4))))


# ── 推荐实验室（真实 PG 加权检索与 A/B 对比，与普通会话完全隔离）─────


def _execute_retrieval(cur: Any, query: str, scene: str, params: dict[str, Any]) -> dict[str, Any]:
    t0 = time.perf_counter()
    title_w = int(params.get("titleWeight", 5))
    body_w = int(params.get("bodyWeight", 3))
    orig_mul = int(params.get("originalTermMultiplier", 2))
    exp_mul = int(params.get("expandedTermMultiplier", 1))
    max_exp = int(params.get("maxExpandedTerms", 4))
    top_k = int(params.get("defaultTopK", 5))
    cand_limit = int(params.get("candidateLimit", 20))

    exp_info = _expand_query_terms(query, max_expanded=max_exp)
    weighted_terms: list[tuple[str, int]] = [(t, orig_mul) for t in exp_info["original"]] + [
        (e["term"], exp_mul) for e in exp_info["expanded"]
    ]
    if not weighted_terms and query.strip():
        weighted_terms = [(query.strip()[:30], orig_mul)]

    table = "demand" if scene == "demand" else "achievement"
    body_col = "description" if scene == "demand" else "tech_intro"

    score_parts: list[str] = []
    sql_params: list[Any] = []
    like_clauses: list[str] = []
    for term, mul in weighted_terms:
        pat = f"%{term}%"
        score_parts.append(
            f"((CASE WHEN t.title ILIKE %s THEN {title_w} ELSE 0 END) + (CASE WHEN COALESCE(t.{body_col}, '') ILIKE %s THEN {body_w} ELSE 0 END)) * %s"
        )
        sql_params.extend([pat, pat, mul])
        like_clauses.append(f"(t.title ILIKE %s OR COALESCE(t.{body_col}, '') ILIKE %s)")

    if not score_parts:
        return {"items": [], "candidateCount": 0, "latencyMs": 0.0, "expansion": exp_info}

    score_expr = " + ".join(score_parts)
    where_like = " OR ".join(like_clauses)
    like_params = [p for term, _ in weighted_terms for p in (f"%{term}%", f"%{term}%")]

    sql = f"""
        SELECT t.id, t.title, COALESCE(i.name, '-') AS org_name, t.status, ({score_expr}) AS score
        FROM {table} t
        LEFT JOIN institution i ON i.id = t.org_id
        WHERE t.status = 'published' AND t.deleted_at IS NULL AND ({where_like})
        ORDER BY score DESC, t.id DESC
        LIMIT %s
    """
    cur.execute(sql, [*sql_params, *like_params, cand_limit])
    rows = cur.fetchall() or []
    items = [
        {
            "rank": idx + 1,
            "id": r["id"],
            "title": r["title"],
            "orgName": r["org_name"],
            "score": int(r["score"] or 0),
            "targetType": table,
        }
        for idx, r in enumerate(rows[:top_k])
    ]
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {"items": items, "candidateCount": len(rows), "latencyMs": latency_ms, "expansion": exp_info}


def run_lab_single(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    query = str(body.get("query") or "").strip()[:500]
    scene = "demand" if body.get("scene") == "demand" else "achievement"
    strategy_id = body.get("strategyId")
    if not query:
        raise bad_request("请输入测试需求")

    with get_cursor(commit=True) as cur:
        if strategy_id:
            cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s", (int(strategy_id),))
        else:
            cur.execute("SELECT * FROM ai_strategy_version WHERE status = 'published' LIMIT 1")
        strat = cur.fetchone()
        if not strat:
            raise not_found("未找到指定推荐策略")

        res = _execute_retrieval(cur, query, scene, strat.get("params") or {})
        cur.execute(
            """INSERT INTO ai_lab_run (run_type, query_text, scene, strategy_a_id, result_payload, latency_ms, created_by)
               VALUES ('single', %s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
            (query, scene, strat["id"], Json(res), res["latencyMs"], actor["userId"]),
        )
        run_row = cur.fetchone()
        audit_record(
            "ai.lab.run",
            "ai_lab_run",
            resource_id=run_row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"scene": scene, "strategy": strat["version_no"], "resultCount": len(res["items"])},
            request_id=request_id,
            cur=cur,
        )
    return {
        "runId": run_row["id"],
        "experimentType": "recall_diagnostic",
        "boundaryNote": "召回阶段诊断实验：验证词库扩展与 SQL 相关度权重，不包含完整 LLM 意图路由与语义重排",
        "strategy": _format_strategy(strat),
        **res,
    }


def run_lab_comparison(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    query = str(body.get("query") or "").strip()[:500]
    scene = "demand" if body.get("scene") == "demand" else "achievement"
    strat_a_id = body.get("strategyAId")
    strat_b_id = body.get("strategyBId")
    if not query or not strat_a_id or not strat_b_id:
        raise bad_request("请填写测试需求并选择对比策略 A 与策略 B")

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s", (int(strat_a_id),))
        strat_a = cur.fetchone()
        cur.execute("SELECT * FROM ai_strategy_version WHERE id = %s", (int(strat_b_id),))
        strat_b = cur.fetchone()
        if not strat_a or not strat_b:
            raise not_found("对比策略不存在")

        res_a = _execute_retrieval(cur, query, scene, strat_a.get("params") or {})
        res_b = _execute_retrieval(cur, query, scene, strat_b.get("params") or {})

        ids_a = {x["id"]: x["rank"] for x in res_a["items"]}
        ids_b = {x["id"]: x["rank"] for x in res_b["items"]}
        common = set(ids_a) & set(ids_b)

        summary = {
            "commonCount": len(common),
            "onlyACount": len(set(ids_a) - set(ids_b)),
            "onlyBCount": len(set(ids_b) - set(ids_a)),
            "rankChanges": [
                {"id": rid, "rankA": ids_a[rid], "rankB": ids_b[rid], "delta": ids_a[rid] - ids_b[rid]}
                for rid in sorted(common)
            ],
        }
        payload = {"a": res_a, "b": res_b, "summary": summary}
        cur.execute(
            """INSERT INTO ai_lab_run (run_type, query_text, scene, strategy_a_id, strategy_b_id, result_payload, latency_ms, created_by)
               VALUES ('comparison', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                query,
                scene,
                strat_a["id"],
                strat_b["id"],
                Json(payload),
                res_a["latencyMs"] + res_b["latencyMs"],
                actor["userId"],
            ),
        )
        run_row = cur.fetchone()
    return {
        "runId": run_row["id"],
        "experimentType": "recall_diagnostic",
        "boundaryNote": "召回阶段诊断对照：基于同一关键词与词库比较两套权重召回差异，不包含完整 LLM 语义重排",
        "strategyA": _format_strategy(strat_a),
        "strategyB": _format_strategy(strat_b),
        **payload,
    }


def list_lab_runs() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT r.id, r.run_type, r.query_text, r.scene, r.latency_ms, r.created_at,
                      sa.version_no AS ver_a, sb.version_no AS ver_b
               FROM ai_lab_run r
               LEFT JOIN ai_strategy_version sa ON sa.id = r.strategy_a_id
               LEFT JOIN ai_strategy_version sb ON sb.id = r.strategy_b_id
               ORDER BY r.id DESC LIMIT 20"""
        )
        items = [
            {
                "id": x["id"],
                "runType": x["run_type"],
                "queryText": x["query_text"],
                "scene": x["scene"],
                "strategyA": x.get("ver_a") or "-",
                "strategyB": x.get("ver_b") or "-",
                "latencyMs": float(x["latency_ms"]) if x.get("latency_ms") is not None else None,
                "createdAt": x["created_at"].isoformat() if hasattr(x.get("created_at"), "isoformat") else "",
            }
            for x in (cur.fetchall() or [])
        ]
    return {"list": items, "total": len(items)}


# ── 用户端曝光/反馈 & 后台反馈复核/样本/漏斗/用量 ─────────────


def record_recommendation_impression(user: dict, turn_id: str, body: AiCardImpressionRequest) -> dict[str, Any]:
    uid = int(user["userId"])
    if body.turnId is not None and body.turnId.strip() != turn_id:
        raise bad_request("请求回合标识与路径不一致")
    with get_cursor(commit=True) as cur:
        row = require_recommendation_card(
            cur, uid, body.recommendationId, body.targetType, body.targetId, turn_id=turn_id
        )
        insert_card_impression(
            cur, row, uid, body.targetType, body.targetId, body.position or 1, body.clientSource or "h5"
        )
    return {"recorded": True, "turnId": turn_id, "recommendationId": row["recommendation_id"]}


def submit_recommendation_feedback(user: dict, turn_id: str, body: dict) -> dict[str, Any]:
    uid = int(user["userId"])
    fb_type = str(body.get("feedbackType") or "").strip()
    reason_code = str(body.get("reasonCode") or "").strip()[:64]
    comment = sanitize_text(str(body.get("comment") or "").strip())[:500]
    result_id = str(body.get("resultId") or "").strip()[:64] or None

    if fb_type not in ("helpful", "unhelpful"):
        raise bad_request("feedbackType 必须为 helpful 或 unhelpful")
    if fb_type == "unhelpful" and reason_code and reason_code not in FEEDBACK_REASONS:
        raise bad_request("不支持的反馈原因编码")

    with get_cursor(commit=True) as cur:
        turn = resolve_recommendation(cur, uid, turn_id)
        if turn["turn_id"] != turn_id:
            raise not_found("推荐回合不存在")
        rec_id = turn["recommendation_id"]
        if result_id is not None:
            card_type = body.get("resultType")
            matches = [
                (kind, identifier)
                for kind, identifier in recommendation_cards(turn)
                if str(identifier) == result_id and (card_type is None or card_type == kind)
            ]
            if len(matches) != 1:
                raise bad_request("反馈指定的卡片不属于当前推荐或标识不唯一")

        cur.execute(
            """INSERT INTO ai_recommendation_feedback
               (turn_id, recommendation_id, user_id, result_id, feedback_type, reason_code, comment, status, revision, history)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', 1, '[]'::jsonb)
               ON CONFLICT (user_id, turn_id) DO UPDATE SET
                 recommendation_id = EXCLUDED.recommendation_id,
                 result_id = EXCLUDED.result_id,
                 feedback_type = EXCLUDED.feedback_type,
                 reason_code = EXCLUDED.reason_code,
                 comment = EXCLUDED.comment,
                 history = COALESCE(ai_recommendation_feedback.history, '[]'::jsonb) || jsonb_build_array(
                     jsonb_build_object(
                         'revision', COALESCE(ai_recommendation_feedback.revision, 1),
                         'status', ai_recommendation_feedback.status,
                         'rootCause', ai_recommendation_feedback.root_cause,
                         'resolutionNote', ai_recommendation_feedback.resolution_note,
                         'feedbackType', ai_recommendation_feedback.feedback_type,
                         'reasonCode', ai_recommendation_feedback.reason_code
                     )
                 ),
                 revision = COALESCE(ai_recommendation_feedback.revision, 1) + 1,
                 status = 'pending',
                 updated_at = NOW()
               RETURNING id, status, revision""",
            (turn_id, rec_id, uid, result_id, fb_type, reason_code, comment),
        )
        fb = cur.fetchone()
    record_product_event(
        "recommendation_feedback",
        actor_user_id=uid,
        target_type="ai_chat_turn",
        target_id=turn.get("id"),
        metadata={
            "source": "ai_match",
            "turnId": turn_id,
            "recommendationId": rec_id,
            "feedbackType": fb_type,
            "reasonCode": reason_code,
        },
    )
    return {"id": fb["id"], "status": fb["status"], "turnId": turn_id, "recommendationId": rec_id}


def list_feedback(status: str = "", feedback_type: str = "") -> dict[str, Any]:
    where = ["1=1"]
    params: list[Any] = []
    if status in ("pending", "processing", "resolved", "rejected"):
        where.append("f.status = %s")
        params.append(status)
    if feedback_type in ("helpful", "unhelpful"):
        where.append("f.feedback_type = %s")
        params.append(feedback_type)
    where_sql = " WHERE " + " AND ".join(where)

    with get_cursor() as cur:
        cur.execute(
            """SELECT f.*, t.user_message,
                      (SELECT COUNT(*) FROM ai_eval_sample s WHERE s.source_fb_id = f.id) AS sample_cnt
               FROM ai_recommendation_feedback f
               LEFT JOIN ai_chat_turn t
                 ON (f.recommendation_id IS NOT NULL AND t.recommendation_id = f.recommendation_id)
                 OR (f.recommendation_id IS NULL AND f.user_id IS NOT NULL AND t.user_id = f.user_id AND t.turn_id = f.turn_id)"""
            + where_sql
            + " ORDER BY f.created_at DESC LIMIT 100",
            params,
        )
        rows = cur.fetchall() or []
        cur.execute(
            """SELECT COUNT(*) FILTER (WHERE status = 'pending') AS pending_cnt,
                      COUNT(*) FILTER (WHERE status = 'processing') AS processing_cnt,
                      COUNT(*) FILTER (WHERE status = 'resolved') AS resolved_cnt,
                      COUNT(*) FILTER (WHERE status = 'rejected') AS rejected_cnt
               FROM ai_recommendation_feedback"""
        )
        summary = cur.fetchone() or {}

    items = [
        {
            "id": r["id"],
            "turnId": r["turn_id"],
            "querySummary": sanitize_text(r.get("user_message") or "")[:100],
            "feedbackType": r["feedback_type"],
            "reasonCode": r.get("reason_code") or "",
            "reasonLabel": FEEDBACK_REASONS.get(r.get("reason_code") or "", r.get("reason_code") or "-"),
            "comment": r.get("comment") or "",
            "resultId": r.get("result_id"),
            "status": r["status"],
            "rootCause": r.get("root_cause") or "",
            "resolutionNote": r.get("resolution_note") or "",
            "convertedSample": int(r.get("sample_cnt") or 0) > 0,
            "createdAt": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else "",
        }
        for r in rows
    ]
    return {
        "list": items,
        "total": len(items),
        "summary": {
            "pending": int(summary.get("pending_cnt") or 0),
            "processing": int(summary.get("processing_cnt") or 0),
            "resolved": int(summary.get("resolved_cnt") or 0),
            "rejected": int(summary.get("rejected_cnt") or 0),
        },
    }


def handle_feedback(actor: dict, fb_id: int, body: dict, request_id: str | None = None) -> dict[str, Any]:
    target_status = str(body.get("status") or "").strip()
    root_cause = str(body.get("rootCause") or "").strip()[:64]
    note = str(body.get("resolutionNote") or "").strip()[:500]
    if target_status not in ("processing", "resolved", "rejected"):
        raise bad_request("目标状态必须为 processing / resolved / rejected")

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM ai_recommendation_feedback WHERE id = %s FOR UPDATE", (fb_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("反馈记录不存在")
        cur_status = row["status"]
        allowed = {
            "pending": {"processing", "resolved", "rejected"},
            "processing": {"resolved", "rejected"},
            "resolved": set(),
            "rejected": set(),
        }
        if target_status not in allowed.get(cur_status, set()):
            raise conflict(f"当前状态 {cur_status} 不允许流转至 {target_status}")

        cur.execute(
            """UPDATE ai_recommendation_feedback
               SET status = %s, root_cause = %s, resolution_note = %s,
                   handled_by = %s, handled_at = NOW(), updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (target_status, root_cause, note, actor["userId"], fb_id),
        )
        updated = cur.fetchone()
        audit_record(
            "ai.feedback.handle",
            "ai_recommendation_feedback",
            resource_id=fb_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"from": cur_status, "to": target_status, "rootCause": root_cause},
            request_id=request_id,
            cur=cur,
        )
    return {"id": updated["id"], "status": updated["status"], "rootCause": updated["root_cause"]}


def create_eval_sample_from_feedback(
    actor: dict, fb_id: int, body: dict, request_id: str | None = None
) -> dict[str, Any]:
    grade = int(body.get("relevanceGrade", 2))
    if grade < 0 or grade > 3:
        raise bad_request("相关性等级须为 0~3")
    with get_cursor(commit=True) as cur:
        cur.execute(
            """SELECT f.id, f.result_id, t.user_message
               FROM ai_recommendation_feedback f
               LEFT JOIN ai_chat_turn t ON t.turn_id = f.turn_id
               WHERE f.id = %s""",
            (fb_id,),
        )
        row = cur.fetchone()
        if not row:
            raise not_found("反馈记录不存在")
        query_summary = sanitize_text(row.get("user_message") or "")[:500] or "脱敏评测样本"
        rel_ids = [row["result_id"]] if (grade >= 2 and row.get("result_id")) else []
        irrel_ids = [row["result_id"]] if (grade <= 1 and row.get("result_id")) else []
        cur.execute(
            """INSERT INTO ai_eval_sample (dataset_version, query_summary, relevant_ids, irrelevant_ids, relevance_grade, source_fb_id, created_by)
               VALUES ('v1', %s, %s, %s, %s, %s, %s) RETURNING *""",
            (query_summary, Json(rel_ids), Json(irrel_ids), grade, fb_id, actor["userId"]),
        )
        sample = cur.fetchone()
        audit_record(
            "ai.eval_sample.create",
            "ai_eval_sample",
            resource_id=sample["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"sourceFeedbackId": fb_id, "grade": grade},
            request_id=request_id,
            cur=cur,
        )
    return {"id": sample["id"], "querySummary": sample["query_summary"], "relevanceGrade": sample["relevance_grade"]}


def list_eval_samples() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM ai_eval_sample ORDER BY id DESC LIMIT 50")
        items = [
            {
                "id": r["id"],
                "datasetVersion": r["dataset_version"],
                "querySummary": r["query_summary"],
                "relevanceGrade": r["relevance_grade"],
                "sourceFeedbackId": r.get("source_fb_id"),
                "createdAt": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else "",
            }
            for r in (cur.fetchall() or [])
        ]
    return {"list": items, "total": len(items)}


def get_ai_funnel(
    days: int = 7,
    *,
    scene: str | None = None,
    strategy_version: str | None = None,
    taxonomy_version: str | None = None,
    attribution_window_days: int | None = None,
) -> dict[str, Any]:
    """真正基于同一推荐请求 Cohort (`recommendation_id`) 的递进转化漏斗。"""
    window_days = max(1, min(90, int(days or 7)))
    attr_days = max(1, min(90, int(attribution_window_days or window_days)))
    observed_at = datetime.now(UTC)
    since = observed_at - timedelta(days=window_days)
    where_parts = ["created_at BETWEEN %s AND %s", "recommendation_id IS NOT NULL"]
    filter_parts: list[str] = []
    params: list[Any] = [attr_days, observed_at, since, observed_at]
    filter_params: list[Any] = []
    for column, value in (
        ("scene", scene),
        ("strategy_version", strategy_version),
        ("taxonomy_version", taxonomy_version),
    ):
        if value:
            where_parts.append(f"{column} = %s")
            filter_parts.append(f"{column} = %s")
            params.append(value.strip())
            filter_params.append(value.strip())

    counts: dict[str, Any] = {}
    data_status = "ok"
    try:
        with get_cursor() as cur:
            from modules.ai.recommendation_facts import fact_table_exists

            use_fact = fact_table_exists(cur)
            if use_fact:
                fact_where = [
                    "f.recommended_at BETWEEN %s AND %s",
                    "f.recommendation_id IS NOT NULL",
                    *(f"f.{p}" for p in filter_parts),
                ]
                turn_where = [
                    "t.created_at BETWEEN %s AND %s",
                    "t.recommendation_id IS NOT NULL",
                    *(f"t.{p}" for p in filter_parts),
                    "NOT EXISTS (SELECT 1 FROM ai_recommendation_fact f2 WHERE f2.recommendation_id = t.recommendation_id)",
                ]
                cohort_sql = f"""
                    SELECT f.recommendation_id, f.user_id, f.status, f.valid_cards AS cards,
                           GREATEST(f.recommended_at, COALESCE(f.completed_at, f.recommended_at)) AS starts_at
                      FROM ai_recommendation_fact f
                     WHERE {" AND ".join(fact_where)}
                    UNION ALL
                    SELECT t.recommendation_id, t.user_id, t.status, t.cards,
                           GREATEST(t.created_at, COALESCE(t.completed_at, t.created_at)) AS starts_at
                      FROM ai_chat_turn t
                     WHERE {" AND ".join(turn_where)}
                """
                exec_params = params + [since, observed_at] + filter_params
            else:
                cohort_sql = f"""
                    SELECT recommendation_id, user_id, status, cards,
                           GREATEST(created_at, COALESCE(completed_at, created_at)) AS starts_at
                      FROM ai_chat_turn
                     WHERE {" AND ".join(where_parts)}
                """
                exec_params = params
            cur.execute(
                f"""
                WITH bounds AS (
                    SELECT make_interval(days => %s) AS duration, %s::timestamptz AS observed_at
                ), cohort AS (
                    {cohort_sql}
                ), valid_cards AS (
                    SELECT DISTINCT c.recommendation_id, c.user_id, c.starts_at,
                           LEAST(c.starts_at + b.duration, b.observed_at) AS ends_at,
                           card->>'card_type' AS target_type, card->>'id' AS target_id
                      FROM cohort c CROSS JOIN bounds b
                      CROSS JOIN LATERAL jsonb_array_elements(
                          CASE WHEN jsonb_typeof(c.cards) = 'array' THEN c.cards ELSE '[]'::jsonb END
                      ) card
                     WHERE c.status = 'succeeded' AND card->>'card_type' IN ('achievement', 'demand')
                       AND jsonb_typeof(card->'id') = 'number' AND card->>'id' ~ '^[1-9][0-9]*$'
                ), impressions AS (
                    SELECT i.recommendation_id, i.user_id, i.target_type, i.target_id, i.created_at
                      FROM valid_cards v JOIN ai_recommendation_impression i
                        ON i.recommendation_id = v.recommendation_id AND i.user_id = v.user_id
                       AND i.target_type = v.target_type AND i.target_id::text = v.target_id
                       AND i.created_at BETWEEN v.starts_at AND v.ends_at
                ), clicks AS (
                    SELECT v.recommendation_id, v.user_id, e.target_type, e.target_id, e.created_at
                      FROM valid_cards v JOIN product_event e
                        ON e.metadata->>'recommendationId' = v.recommendation_id AND e.actor_user_id = v.user_id
                       AND e.target_type = v.target_type AND e.target_id::text = v.target_id
                       AND e.created_at BETWEEN v.starts_at AND v.ends_at
                     WHERE e.event_name = 'ai_result_clicked' AND e.metadata->>'source' = 'api'
                ), strict_clicks AS (
                    SELECT c.* FROM clicks c WHERE EXISTS (
                        SELECT 1 FROM impressions i WHERE i.recommendation_id = c.recommendation_id
                           AND i.user_id = c.user_id AND i.target_type = c.target_type AND i.target_id = c.target_id
                           AND i.created_at <= c.created_at
                    )
                ), cooperations AS (
                    SELECT a.cooperation_id, a.recommendation_id, a.user_id, a.result_type, a.result_id, a.attributed_at
                      FROM valid_cards v JOIN ai_cooperation_attribution a
                        ON a.recommendation_id = v.recommendation_id AND a.user_id = v.user_id
                       AND a.result_type = v.target_type AND a.result_id::text = v.target_id
                       AND a.attributed_at BETWEEN v.starts_at AND v.ends_at
                      JOIN cooperation_intent i ON i.id = a.cooperation_id AND i.initiator_user_id = a.user_id
                       AND i.target_type = a.result_type AND i.target_id = a.result_id
                     WHERE a.attribution_type = 'direct'
                )
                SELECT
                    (SELECT COUNT(*) FROM cohort) AS requested,
                    (SELECT COUNT(*) FROM cohort WHERE status = 'succeeded') AS completed,
                    (SELECT COUNT(DISTINCT recommendation_id) FROM valid_cards) AS with_results,
                    (SELECT COUNT(DISTINCT recommendation_id) FROM impressions) AS impressions,
                    (SELECT COUNT(DISTINCT recommendation_id) FROM strict_clicks) AS clicks,
                    (SELECT COUNT(DISTINCT a.recommendation_id) FROM cooperations a WHERE EXISTS (
                        SELECT 1 FROM strict_clicks c WHERE c.recommendation_id = a.recommendation_id
                           AND c.user_id = a.user_id AND c.target_type = a.result_type AND c.target_id = a.result_id
                           AND c.created_at <= a.attributed_at
                    )) AS cooperations,
                    (SELECT COUNT(*) FROM impressions) AS raw_impressions,
                    (SELECT COUNT(*) FROM clicks) AS raw_clicks,
                    (SELECT COUNT(DISTINCT cooperation_id) FROM cooperations) AS raw_cooperations
                """,
                exec_params,
            )
            counts = cur.fetchone() or {}
    except Exception:
        data_status = "degraded"

    def count(key: str) -> int | None:
        return int(counts.get(key) or 0) if data_status == "ok" else None

    return {
        "windowDays": window_days,
        "cohortWindowDays": window_days,
        "attributionWindowDays": attr_days,
        "dataStatus": data_status,
        "rawCounts": {
            "impressions": count("raw_impressions"),
            "clicks": count("raw_clicks"),
            "cooperations": count("raw_cooperations"),
        },
        "stages": [
            {"key": key, "label": label, "count": count(column), "collected": data_status == "ok"}
            for key, column, label in (
                ("requested", "requested", "发起推荐"),
                ("completed", "completed", "成功获得推荐"),
                ("with_results", "with_results", "返回有效卡片"),
                ("impression", "impressions", "实际曝光"),
                ("clicked", "clicks", "点击推荐"),
                ("cooperation", "cooperations", "发起合作归因"),
            )
        ],
    }


def record_llm_usage_event(event: dict[str, Any]) -> bool:
    """按 llm_call_id 幂等写入 LLM Token 计量事件（委托 core.llm_usage）。"""
    from core.llm_usage import record_llm_usage_event as _core_record

    return _core_record(event, cursor_factory=get_cursor)


def get_ai_usage(days: int = 7) -> dict[str, Any]:
    window_days = max(1, min(90, int(days or 7)))
    since = datetime.now(UTC) - timedelta(days=window_days)
    chat_turns = eval_tasks = 0
    total_calls = succeeded_calls = failed_calls = reported_calls = unknown_calls = 0
    data_status = "unavailable"
    prompt_tokens = completion_tokens = cached_tokens = total_tokens = None
    usage_source = "unavailable"
    by_model: list[dict[str, Any]] = []
    by_stage: list[dict[str, Any]] = []
    note = "当前模型网关尚未落库 provider_reported Token 账本，如实标注未采集，不估算或虚构金额。"
    try:
        with get_cursor() as cur:
            from modules.ai.recommendation_facts import fact_table_exists

            if fact_table_exists(cur):
                cur.execute("SELECT COUNT(*) AS c FROM ai_recommendation_fact WHERE recommended_at >= %s", (since,))
                fact_turns = int((cur.fetchone() or {}).get("c") or 0)
                cur.execute(
                    """
                    SELECT COUNT(*) AS c FROM ai_chat_turn t
                     WHERE t.created_at >= %s
                       AND (
                           t.recommendation_id IS NULL
                           OR NOT EXISTS (
                               SELECT 1 FROM ai_recommendation_fact f2
                                WHERE f2.recommendation_id = t.recommendation_id
                           )
                       )
                    """,
                    (since,),
                )
                extra_turns = int((cur.fetchone() or {}).get("c") or 0)
                chat_turns = fact_turns + extra_turns
            else:
                cur.execute("SELECT COUNT(*) AS c FROM ai_chat_turn WHERE created_at >= %s", (since,))
                chat_turns = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT COUNT(*) AS c FROM ai_task WHERE created_at >= %s", (since,))
            eval_tasks = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute("SELECT to_regclass('ai_llm_usage_event') AS rel")
            if (cur.fetchone() or {}).get("rel"):
                cur.execute(
                    """SELECT COUNT(*) AS total_calls,
                              COUNT(*) FILTER (WHERE status = 'succeeded') AS ok_calls,
                              COUNT(*) FILTER (WHERE status = 'failed') AS err_calls,
                              COUNT(*) FILTER (WHERE status NOT IN ('succeeded', 'failed')) AS unknown_calls,
                              COUNT(*) FILTER (WHERE usage_source = 'provider_reported') AS rep_calls,
                              SUM(prompt_tokens) FILTER (WHERE usage_source = 'provider_reported') AS pt,
                              SUM(completion_tokens) FILTER (WHERE usage_source = 'provider_reported') AS ct,
                              SUM(cached_tokens) FILTER (WHERE usage_source = 'provider_reported') AS cat,
                              SUM(total_tokens) FILTER (WHERE usage_source = 'provider_reported') AS tt
                       FROM ai_llm_usage_event
                       WHERE created_at >= %s""",
                    (since,),
                )
                u = cur.fetchone() or {}
                data_status = "ok"
                total_calls = int(u.get("total_calls") or 0)
                succeeded_calls = int(u.get("ok_calls") or 0)
                failed_calls = int(u.get("err_calls") or 0)
                unknown_calls = int(u.get("unknown_calls") or 0)
                reported_calls = int(u.get("rep_calls") or 0)
                if reported_calls > 0:
                    usage_source = "provider_reported"
                    prompt_tokens = int(u["pt"]) if u.get("pt") is not None else None
                    completion_tokens = int(u["ct"]) if u.get("ct") is not None else None
                    cached_tokens = int(u["cat"]) if u.get("cat") is not None else None
                    total_tokens = int(u["tt"]) if u.get("tt") is not None else None
                    note = f"已统计 {reported_calls} 次服务商实报模型调用（总调用 {total_calls} 次）；未配置模型单价前不估算金额。"
                elif total_calls > 0:
                    note = f"已记录 {total_calls} 次模型调用，但服务商未返回 Token 明细（usageSource=unavailable）。"

                cur.execute(
                    """SELECT model, COUNT(*) AS calls,
                              COUNT(*) FILTER (WHERE status = 'succeeded') AS ok_calls,
                              SUM(total_tokens) FILTER (WHERE usage_source = 'provider_reported') AS tokens,
                              ROUND(AVG(latency_ms)) AS avg_latency_ms
                       FROM ai_llm_usage_event
                       WHERE created_at >= %s
                       GROUP BY model
                       ORDER BY calls DESC
                       LIMIT 20""",
                    (since,),
                )
                by_model = [
                    {
                        "model": str(r.get("model") or "unknown"),
                        "calls": int(r.get("calls") or 0),
                        "successRate": round(int(r.get("ok_calls") or 0) / int(r["calls"]), 4)
                        if r.get("calls")
                        else None,
                        "totalTokens": int(r["tokens"]) if r.get("tokens") is not None else None,
                        "avgLatencyMs": int(r["avg_latency_ms"]) if r.get("avg_latency_ms") is not None else None,
                    }
                    for r in (cur.fetchall() or [])
                ]

                cur.execute(
                    """SELECT stage, COUNT(*) AS calls,
                              ROUND(AVG(latency_ms)) AS avg_latency_ms
                       FROM ai_llm_usage_event
                       WHERE created_at >= %s
                       GROUP BY stage
                       ORDER BY calls DESC
                       LIMIT 20""",
                    (since,),
                )
                by_stage = [
                    {
                        "stage": str(r.get("stage") or "unknown"),
                        "calls": int(r.get("calls") or 0),
                        "avgLatencyMs": int(r["avg_latency_ms"]) if r.get("avg_latency_ms") is not None else None,
                    }
                    for r in (cur.fetchall() or [])
                ]
    except Exception:
        data_status = "degraded"
    return {
        "windowDays": window_days,
        "usageSource": usage_source,
        "dataStatus": data_status,
        "note": note,
        "chatTurns": chat_turns,
        "evaluationTasks": eval_tasks,
        "totalCalls": total_calls,
        "succeededCalls": succeeded_calls,
        "failedCalls": failed_calls,
        "unknownCalls": unknown_calls,
        "reportedCalls": reported_calls,
        "coverageRate": round(reported_calls / total_calls, 4) if total_calls > 0 else None,
        "promptTokens": prompt_tokens,
        "completionTokens": completion_tokens,
        "cachedTokens": cached_tokens,
        "totalTokens": total_tokens,
        "estimatedCost": None,
        "byModel": by_model,
        "byStage": by_stage,
    }
