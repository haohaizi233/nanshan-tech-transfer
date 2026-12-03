"""生产 AI 推荐策略与行业词库运行时解析器（Phase P4-R2 Batch C）。

职责：
1. 从 `ai_strategy_version`（published）与 `ai_taxonomy_version`（published）解析不可变快照。
2. 严禁读取 `ai_taxonomy_term` 未发布草稿，确保草稿编辑绝不影响生产推荐。
3. 异常时完整回退到纯净稳定基线（绝不混杂部分 DB 状态与部分基线）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import db

BASELINE_STRATEGY_PARAMS: dict[str, Any] = {
    "titleWeight": 5,
    "bodyWeight": 3,
    "originalTermMultiplier": 3,
    "expandedTermMultiplier": 1,
    "maxExpandedTerms": 4,
    "candidateLimit": 20,
    "defaultTopK": 5,
    "maxTopK": 10,
    "enableLlmRerank": True,
    "fallbackMode": "rule_rerank",
}

_VALID_FALLBACK_MODES = frozenset({"rule_rerank", "deterministic_score", "retrieval_only", "fail_closed"})


def compute_params_hash(params: dict[str, Any]) -> str:
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _build_taxonomy_terms_from_snapshot(raw_snapshot: Any) -> dict[str, list[str]]:
    if isinstance(raw_snapshot, str):
        try:
            raw_snapshot = json.loads(raw_snapshot)
        except Exception:
            return {}
    if not isinstance(raw_snapshot, list):
        return {}
    out: dict[str, list[str]] = {}
    for row in raw_snapshot[:200]:
        if not isinstance(row, dict):
            continue
        std = str(row.get("standardTerm") or row.get("standard_term") or "").strip()
        if not std:
            continue
        terms: list[str] = []
        for item in row.get("synonyms") or []:
            t = str(item).strip()
            if t and t != std and t not in terms:
                terms.append(t)
        abbr = str(row.get("enAbbr") or row.get("en_abbr") or "").strip()
        if abbr and abbr != std and abbr not in terms:
            terms.append(abbr)
        for item in row.get("relatedTerms") or row.get("related_terms") or []:
            t = str(item).strip()
            if t and t != std and t not in terms:
                terms.append(t)
        if terms:
            out[std] = terms[:12]
    return out


def resolve_active_strategy_snapshot(cur: Any = None) -> dict[str, Any]:
    """解析当前线上生效的不可变策略与已发布词库快照；异常时安全回退到纯净基线。"""
    strategy_id: int | None = None
    strategy_version = "baseline-v1"
    params = dict(BASELINE_STRATEGY_PARAMS)
    taxonomy_version = "baseline-v1"
    taxonomy_terms: dict[str, list[str]] = {}
    source = "baseline"

    def _query(c: Any) -> None:
        nonlocal strategy_id, strategy_version, params, taxonomy_version, taxonomy_terms, source
        c.execute("SELECT to_regclass('ai_strategy_version') AS s_rel, to_regclass('ai_taxonomy_version') AS tv_rel")
        rels = c.fetchone() or {}
        if rels.get("s_rel"):
            c.execute(
                """SELECT id, version_no, params
                   FROM ai_strategy_version
                   WHERE status = 'published'
                   ORDER BY id DESC
                   LIMIT 1"""
            )
            s_row = c.fetchone()
            if s_row:
                strategy_id = int(s_row["id"])
                strategy_version = str(s_row["version_no"])
                raw_params = s_row.get("params") or {}
                if isinstance(raw_params, dict):
                    merged = dict(BASELINE_STRATEGY_PARAMS)
                    merged.update({k: v for k, v in raw_params.items() if k in BASELINE_STRATEGY_PARAMS})
                    if merged.get("fallbackMode") not in _VALID_FALLBACK_MODES:
                        merged["fallbackMode"] = "rule_rerank"
                    params = merged
                source = "published_db"

        if rels.get("tv_rel"):
            c.execute(
                """SELECT version_no, terms_snapshot
                   FROM ai_taxonomy_version
                   WHERE status = 'published'
                   ORDER BY id DESC
                   LIMIT 1"""
            )
            tv = c.fetchone()
            if tv and tv.get("version_no"):
                taxonomy_version = str(tv["version_no"])
                taxonomy_terms = _build_taxonomy_terms_from_snapshot(tv.get("terms_snapshot"))

    try:
        if cur is not None:
            _query(cur)
        else:
            with db.get_cursor() as db_cur:
                _query(db_cur)
    except Exception:
        strategy_id = None
        strategy_version = "baseline-v1"
        params = dict(BASELINE_STRATEGY_PARAMS)
        taxonomy_version = "baseline-v1"
        taxonomy_terms = {}
        source = "baseline_fallback"

    snapshot_payload = {
        "strategyVersion": strategy_version,
        "strategySchemaVersion": 1,
        "strategyParams": params,
        "taxonomyVersion": taxonomy_version,
        "taxonomyTerms": taxonomy_terms,
    }
    return {
        "strategyId": strategy_id,
        "strategySchemaVersion": 1,
        "strategyVersion": strategy_version,
        "strategyParams": params,
        "taxonomyVersion": taxonomy_version,
        "taxonomyTerms": taxonomy_terms,
        "snapshotHash": compute_params_hash(snapshot_payload),
        "source": source,
    }
