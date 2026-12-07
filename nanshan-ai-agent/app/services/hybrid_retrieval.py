"""混合多路召回、RRF 融合、硬约束复核与可追溯证据链（Phase P6 / D04-D06）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services import retrieval, taxonomy
from app.services.achievement_service import get_allowed_maturity_levels
from app.services.embedding_service import (
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
    canonical_entity_text,
    cosine_similarity,
)

_ALLOWED_EVIDENCE_FIELDS = (
    "title",
    "tech_intro",
    "description",
    "application_fields",
    "innovation_points",
    "region",
    "coop_mode",
)


@dataclass(frozen=True)
class RecallHit:
    item_id: int
    channel: str
    raw_score: float
    rank: int
    reason: str


def _item_text_fields(entity_type: str, item: dict[str, Any]) -> dict[str, str]:
    if entity_type == "achievement":
        return {
            "title": str(item.get("title") or ""),
            "tech_intro": str(item.get("tech_intro") or ""),
            "application_fields": " ".join(str(x) for x in (item.get("application_fields") or []) if x),
            "innovation_points": " ".join(str(x) for x in (item.get("innovation_points") or []) if x),
        }
    return {
        "title": str(item.get("title") or ""),
        "description": str(item.get("description") or ""),
        "region": str(item.get("region") or ""),
        "coop_mode": " ".join(str(x) for x in (item.get("coop_mode") or []) if x),
    }


def _trigrams(text: str) -> set[str]:
    s = "".join(str(text or "").lower().split())
    if len(s) < 2:
        return {s} if s else set()
    grams = {s[i : i + 2] for i in range(len(s) - 1)}
    if len(s) >= 3:
        grams.update(s[i : i + 3] for i in range(len(s) - 2))
    return grams


def verify_hard_constraints(
    entity_type: str,
    item: dict[str, Any],
    constraints: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """严格硬约束核验：向量相似度或 RRF 分数绝不可覆盖任何硬约束。"""
    if item.get("status") != "published" or item.get("deleted_at") is not None:
        return False, "unpublished_or_deleted"

    cfg = constraints or {}
    exclude_owner = cfg.get("exclude_owner_user_id")
    if exclude_owner is not None and item.get("owner_user_id") == exclude_owner:
        return False, "excluded_owner"

    target_ids = cfg.get("target_ids")
    if target_ids is not None and int(item["id"]) not in {int(x) for x in target_ids}:
        return False, "outside_target_ids"

    blob = " ".join(_item_text_fields(entity_type, item).values()).lower()
    for neg in cfg.get("negated_terms") or []:
        term = str(neg or "").strip().lower()
        if term and term in blob:
            return False, f"negated_term:{term}"

    if entity_type == "achievement":
        min_maturity = cfg.get("min_maturity")
        if min_maturity:
            allowed_mat = set(get_allowed_maturity_levels(min_maturity))
            if allowed_mat and item.get("maturity_level") not in allowed_mat:
                return False, "maturity_below_min"
        min_price = cfg.get("min_price_wan")
        max_price = cfg.get("max_price_wan")
        if not taxonomy.amount_band_matches(
            min_price, max_price, item.get("price_min_wan"), item.get("price_max_wan")
        ):
            return False, "price_band_mismatch"
    else:
        region = str(cfg.get("region") or "").strip().lower()
        if region:
            item_region = str(item.get("region") or "").strip().lower()
            if region not in item_region:
                return False, "region_mismatch"
        min_budget = cfg.get("min_budget_wan")
        max_budget = cfg.get("max_budget_wan")
        if not taxonomy.amount_band_matches(
            min_budget, max_budget, item.get("budget_min_wan"), item.get("budget_max_wan")
        ):
            return False, "budget_band_mismatch"
        coop_modes = [str(m).strip().lower() for m in (cfg.get("coop_modes") or []) if str(m).strip()]
        if coop_modes:
            item_modes = {str(m).strip().lower() for m in (item.get("coop_mode") or []) if str(m).strip()}
            if not (item_modes & set(coop_modes)):
                return False, "coop_mode_mismatch"

    return True, "ok"


def rrf_fuse(
    channel_hits: dict[str, list[RecallHit]],
    *,
    k: int = 60,
    weights: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion (RRF)，保留每条候选的各路召回来源、排名和依据。"""
    w = weights or {
        "keyword": 1.2,
        "trigram": 0.9,
        "semantic_vector": 1.0,
        "taxonomy": 1.0,
        "graph": 0.85,
    }
    merged: dict[int, dict[str, Any]] = {}
    for channel, hits in channel_hits.items():
        ch_weight = float(w.get(channel, 1.0))
        for hit in hits:
            entry = merged.setdefault(
                hit.item_id,
                {
                    "id": hit.item_id,
                    "rrfScore": 0.0,
                    "channels": [],
                    "channelRanks": {},
                    "channelScores": {},
                    "reasons": [],
                },
            )
            entry["rrfScore"] += ch_weight / (k + max(1, int(hit.rank)))
            if channel not in entry["channels"]:
                entry["channels"].append(channel)
            entry["channelRanks"][channel] = int(hit.rank)
            entry["channelScores"][channel] = round(float(hit.raw_score), 6)
            if hit.reason and hit.reason not in entry["reasons"]:
                entry["reasons"].append(hit.reason)

    ranked = sorted(merged.values(), key=lambda x: (-x["rrfScore"], x["id"]))
    for row in ranked:
        row["rrfScore"] = round(row["rrfScore"], 6)
    return ranked


def rerank_with_features(
    query: str,
    entity_type: str,
    candidates_with_prov: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    literal_terms: tuple[str, ...] = (),
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """确定性特征重排：结合 RRF 融合分、标题精确词命中与元数据完整度。"""
    q_lower = str(query or "").strip().lower()
    terms = [t.lower() for t in literal_terms if t]

    def _score_pair(pair: tuple[dict[str, Any], dict[str, Any]]) -> tuple[float, str, int]:
        item, prov = pair
        title = str(item.get("title") or "").lower()
        body = " ".join(_item_text_fields(entity_type, item).values()).lower()
        score = float(prov.get("rrfScore") or 0.0) * 100.0
        if q_lower and q_lower in title:
            score += 12.0
        for t in terms:
            if t in title:
                score += 6.0
            elif t in body:
                score += 2.0
        # 完整度加分（有摘要/应用领域或地区描述）
        if item.get("tech_intro") or item.get("description"):
            score += 0.5
        if len(prov.get("channels") or []) >= 2:
            score += 1.5
        prov["rerankScore"] = round(score, 4)
        return (score, str(item.get("created_at") or ""), -int(item["id"]))

    return sorted(candidates_with_prov, key=_score_pair, reverse=True)


def build_grounded_evidence_chain(
    query: str,
    entity_type: str,
    item: dict[str, Any],
    provenance: dict[str, Any],
    *,
    terms: tuple[str, ...] = (),
) -> list[dict[str, str]]:
    """构造可追溯、仅引用允许字段原文的证据链（最多 3 条）。"""
    evidence: list[dict[str, str]] = []
    search_terms = [t.lower() for t in terms if t] or [w.lower() for w in query.split() if len(w) >= 2]

    for field in _ALLOWED_EVIDENCE_FIELDS:
        val = item.get(field)
        if not val:
            continue
        text = "；".join(str(x) for x in val) if isinstance(val, list) else str(val)
        text = text.strip()
        if not text:
            continue
        lower_text = text.lower()
        if any(t in lower_text for t in search_terms) or field == "title":
            evidence.append(
                {
                    "field": field,
                    "quote": text[:80],
                    "channels": ",".join(provenance.get("channels") or []),
                }
            )
        if len(evidence) >= 3:
            break

    if not evidence and provenance.get("reasons"):
        evidence.append(
            {
                "field": "title",
                "quote": str(item.get("title") or "")[:80],
                "channels": ",".join(provenance.get("channels") or []),
            }
        )
    return evidence


class HybridRetrievalEngine:
    """四路混合召回引擎：Keyword + Trigram + Semantic Vector + Taxonomy。"""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider | None = None,
        semantic_min_similarity: float = 0.22,
    ) -> None:
        self.embedding_provider = embedding_provider or DeterministicHashEmbeddingProvider()
        self.semantic_min_similarity = semantic_min_similarity

    def search(
        self,
        *,
        entity_type: str,
        query: str,
        corpus: list[dict[str, Any]],
        keywords: list[str] | None = None,
        constraints: dict[str, Any] | None = None,
        top_k: int = 10,
        precomputed_embeddings: dict[int, list[float]] | None = None,
        vector_hits: list[RecallHit] | None = None,
        graph_hits: list[RecallHit] | None = None,
        enable_vector_channel: bool = True,
        enable_trigram_channel: bool = True,
        rrf_k: int = 60,
        rerank_limit: int = 20,
        score_threshold: float = 0.0,
    ) -> dict[str, Any]:
        clean_query = str(query or "").strip()
        kw_list = list(keywords or ([clean_query] if clean_query else []))
        plan = retrieval.build_term_plan(kw_list, taxonomy.KEYWORD_EXPANSIONS)

        # 1. Keyword channel (exact / literal terms weighted higher)
        kw_scored: list[tuple[float, dict[str, Any]]] = []
        if plan.literal:
            literal_plan = retrieval.TermPlan(literal=plan.literal, expanded=())
            scores = retrieval.score_items(entity_type, corpus, literal_plan)
            for item, sc in zip(corpus, scores, strict=True):
                if sc > 0:
                    kw_scored.append((float(sc), item))
        elif clean_query:
            q_l = clean_query.lower()
            for item in corpus:
                blob = " ".join(_item_text_fields(entity_type, item).values()).lower()
                if q_l in blob:
                    kw_scored.append((3.0, item))
        kw_scored.sort(key=lambda x: (x[0], str(x[1].get("created_at") or "")), reverse=True)
        keyword_hits = [
            RecallHit(
                item_id=int(item["id"]),
                channel="keyword",
                raw_score=sc,
                rank=idx + 1,
                reason=f"关键词命中({sc:.1f})",
            )
            for idx, (sc, item) in enumerate(kw_scored[:50])
        ]

        # 2. Trigram fuzzy channel
        trigram_hits: list[RecallHit] = []
        if enable_trigram_channel:
            q_grams = _trigrams(clean_query or " ".join(kw_list))
            tri_scored: list[tuple[float, dict[str, Any]]] = []
            if q_grams:
                for item in corpus:
                    text_blob = " ".join(_item_text_fields(entity_type, item).values())
                    d_grams = _trigrams(text_blob)
                    if not d_grams:
                        continue
                    overlap = len(q_grams & d_grams) / max(1, len(q_grams))
                    if overlap >= 0.18:
                        tri_scored.append((overlap, item))
            tri_scored.sort(key=lambda x: x[0], reverse=True)
            trigram_hits = [
                RecallHit(
                    item_id=int(item["id"]),
                    channel="trigram",
                    raw_score=sc,
                    rank=idx + 1,
                    reason=f"字形相似度({sc:.2f})",
                )
                for idx, (sc, item) in enumerate(tri_scored[:50])
            ]

        # 3. Taxonomy synonym / expansion channel
        tax_scored: list[tuple[float, dict[str, Any]]] = []
        if plan.expanded:
            scores = retrieval.score_items(entity_type, corpus, plan)
            for item, sc in zip(corpus, scores, strict=True):
                if sc > 0:
                    tax_scored.append((float(sc), item))
        tax_scored.sort(key=lambda x: x[0], reverse=True)
        taxonomy_hits = [
            RecallHit(
                item_id=int(item["id"]),
                channel="taxonomy",
                raw_score=sc,
                rank=idx + 1,
                reason=f"同义词与分类扩展({sc:.1f})",
            )
            for idx, (sc, item) in enumerate(tax_scored[:50])
        ]

        # 4. Semantic vector channel:
        # 优先直接采信外部 pgvector 独立召回结果，避免在线重复计算文档向量；
        # 仅在未传入 vector_hits 且通道开启时，使用进程内向量器回退（用于离线/单测）。
        degraded_channels: list[str] = []
        disabled_channels: list[str] = []
        if not enable_trigram_channel:
            disabled_channels.append("trigram")
        semantic_hits: list[RecallHit] = []
        if not enable_vector_channel:
            disabled_channels.append("semantic_vector")
        elif vector_hits is not None:
            semantic_hits = list(vector_hits)
        else:
            try:
                q_vec = self.embedding_provider.embed(clean_query or " ".join(kw_list))
                sem_scored: list[tuple[float, dict[str, Any]]] = []
                for item in corpus:
                    item_id = int(item["id"])
                    if precomputed_embeddings and item_id in precomputed_embeddings:
                        d_vec = precomputed_embeddings[item_id]
                    else:
                        d_vec = self.embedding_provider.embed(canonical_entity_text(entity_type, item))
                    sim = cosine_similarity(q_vec, d_vec)
                    if sim >= self.semantic_min_similarity:
                        sem_scored.append((sim, item))
                sem_scored.sort(key=lambda x: x[0], reverse=True)
                semantic_hits = [
                    RecallHit(
                        item_id=int(item["id"]),
                        channel="semantic_vector",
                        raw_score=sim,
                        rank=idx + 1,
                        reason=f"语义向量({sim:.2f})",
                    )
                    for idx, (sim, item) in enumerate(sem_scored[:50])
                ]
            except Exception as exc:
                from app.services.retrieval_diagnostics import RetrievalErrorCode, record_channel_event

                record_channel_event(
                    "semantic_vector",
                    status="degraded",
                    error_code=RetrievalErrorCode.EMBEDDING_PROVIDER_ERROR,
                    detail=type(exc).__name__,
                )
                degraded_channels.append("semantic_vector")

        channel_hits = {
            "keyword": keyword_hits,
            "trigram": trigram_hits,
            "semantic_vector": semantic_hits,
            "taxonomy": taxonomy_hits,
        }
        if graph_hits:
            channel_hits["graph"] = list(graph_hits)
        fused = rrf_fuse(channel_hits, k=max(1, int(rrf_k)))

        by_id = {int(item["id"]): item for item in corpus}
        verified_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
        filtered_by_hard_constraint: list[dict[str, Any]] = []

        for prov in fused:
            item = by_id.get(prov["id"])
            if item is None:
                continue
            ok, reason = verify_hard_constraints(entity_type, item, constraints)
            if not ok:
                filtered_by_hard_constraint.append({"id": prov["id"], "reason": reason})
                continue
            verified_pairs.append((item, prov))

        rerank_cap = max(1, int(rerank_limit))
        reranked = rerank_with_features(
            clean_query,
            entity_type,
            verified_pairs[:rerank_cap],
            literal_terms=plan.literal,
        )
        if score_threshold > 0:
            reranked = [
                (item, prov)
                for item, prov in reranked
                if float(prov.get("rerankScore") or 0.0) >= float(score_threshold)
            ]
        reranked = reranked[: max(1, int(top_k))]

        results: list[dict[str, Any]] = []
        for item, prov in reranked:
            evidence = build_grounded_evidence_chain(
                clean_query,
                entity_type,
                item,
                prov,
                terms=plan.all_terms,
            )
            results.append(
                {
                    "id": int(item["id"]),
                    "title": item.get("title"),
                    "item": item,
                    "provenance": prov,
                    "evidence": evidence,
                }
            )

        return {
            "entityType": entity_type,
            "query": clean_query,
            "results": results,
            "diagnostics": {
                "degradedChannels": degraded_channels,
                "disabledChannels": disabled_channels,
                "filteredByHardConstraint": filtered_by_hard_constraint,
                "channelCounts": {k: len(v) for k, v in channel_hits.items()},
                "fusedCount": len(fused),
                "returnedCount": len(results),
            },
        }
