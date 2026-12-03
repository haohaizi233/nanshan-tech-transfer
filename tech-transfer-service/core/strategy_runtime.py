"""生产 AI 推荐策略与行业词库运行时解析器（Phase P4-R Batch B）。

职责：
1. 从 `ai_strategy_version`（published）与 `ai_taxonomy_term`（enabled）解析不可变策略快照。
2. 当尚未发布策略时，返回与 `nanshan-ai-agent/app/services/taxonomy.py` 完全一致的稳定基线。
3. 为每次推荐请求生成包含 `snapshotHash` 的不可变快照，确保任务执行期间策略版本不会漂移。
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


def compute_params_hash(params: dict[str, Any]) -> str:
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def resolve_active_strategy_snapshot(cur: Any = None) -> dict[str, Any]:
    """解析当前线上生效的不可变策略与词库快照；异常时安全回退到稳定基线。"""
    strategy_id: int | None = None
    strategy_version = "baseline-v1"
    params = dict(BASELINE_STRATEGY_PARAMS)
    taxonomy_version = "taxonomy-v1"
    taxonomy_terms: dict[str, list[str]] = {}
    source = "baseline"

    def _query(c: Any) -> None:
        nonlocal strategy_id, strategy_version, params, taxonomy_version, source
        c.execute("SELECT to_regclass('ai_strategy_version') AS s_rel, to_regclass('ai_taxonomy_term') AS t_rel")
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
                    if merged.get("fallbackMode") not in {
                        "rule_rerank",
                        "deterministic_score",
                        "retrieval_only",
                        "fail_closed",
                    }:
                        merged["fallbackMode"] = "rule_rerank"
                    params = merged
                source = "published_db"

        if rels.get("t_rel"):
            c.execute(
                """SELECT standard_term, synonyms, related_terms, en_abbr
                   FROM ai_taxonomy_term
                   WHERE enabled = TRUE
                   ORDER BY id ASC
                   LIMIT 200"""
            )
            for row in c.fetchall() or []:
                std = str(row.get("standard_term") or "").strip()
                if not std:
                    continue
                terms: list[str] = []
                for item in row.get("synonyms") or []:
                    t = str(item).strip()
                    if t and t != std and t not in terms:
                        terms.append(t)
                abbr = str(row.get("en_abbr") or "").strip()
                if abbr and abbr != std and abbr not in terms:
                    terms.append(abbr)
                for item in row.get("related_terms") or []:
                    t = str(item).strip()
                    if t and t != std and t not in terms:
                        terms.append(t)
                if terms:
                    taxonomy_terms[std] = terms[:12]

        c.execute("SELECT to_regclass('ai_taxonomy_version') AS tv_rel")
        if (c.fetchone() or {}).get("tv_rel"):
            c.execute("SELECT version_no FROM ai_taxonomy_version WHERE status = 'published' ORDER BY id DESC LIMIT 1")
            tv = c.fetchone()
            if tv and tv.get("version_no"):
                taxonomy_version = str(tv["version_no"])

    try:
        if cur is not None:
            _query(cur)
        else:
            with db.get_cursor() as db_cur:
                _query(db_cur)
    except Exception:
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
