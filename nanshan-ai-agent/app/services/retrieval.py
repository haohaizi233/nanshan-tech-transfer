"""检索层公共构造：词条分层、相关度表达式、硬性条件片段。

修复的核心问题（真实库验证）：

1. **候选池按创建时间截断**：旧实现是 ``ORDER BY created_at DESC LIMIT 50``
   之后再在 Python 端打分。命中数超过 50 时，"最新但低相关"的内容会把
   "历史但高相关"的成果挤出候选池，相关性根本没机会生效。
   修复：把相关度计算下沉到 SQL，``ORDER BY 相关度 DESC, created_at DESC``，
   created_at 只作同分时的次级排序键。

2. **同义词 OR 爆炸**：一个"人工智能"展开成 8 个词、每词 5 个字段，
   候选池被"AI / 机器学习 / deep learning"这类宽松命中污染。
   修复：词条分层——用户原词系数 3、同义扩展系数 1，且扩展词数量受控。

3. **价格硬过滤把整库清空**：生产库 222/223 条成果报价为「面议」
   （price_min_wan / price_max_wan 均为 NULL），旧条件
   ``price_max_wan IS NOT NULL AND price_max_wan <= 上限``
   会把整个成果库过滤干净，用户问「100 万元以内的成果」恒定 0 条。
   修复：区间重叠语义——价格未知 ≠ 价格不符，不排除；非法数值才排除。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services import taxonomy
from app.services.query_utils import MAX_SEARCH_TERMS, escape_like_term, normalize_search_terms, recall_fragments


@dataclass(frozen=True)
class StrategyConfig:
    """检索阶段生效的策略参数（默认与 taxonomy.py 基线常量完全一致）。"""

    title_weight: int = taxonomy.TITLE_WEIGHT
    body_weight: int = taxonomy.BODY_WEIGHT
    literal_multiplier: int = taxonomy.LITERAL_TERM_MULTIPLIER
    expanded_multiplier: int = taxonomy.EXPANDED_TERM_MULTIPLIER
    max_expanded_terms: int = taxonomy.MAX_EXPANDED_TERMS
    candidate_limit: int = 50
    retrieval_engine: str = "legacy"
    embedding_model: str = "hash-ngram-v1"
    enable_vector_channel: bool = True
    enable_trigram_channel: bool = True
    enable_graph_channel: bool = False
    rrf_k: int = 60
    rerank_limit: int = 20
    score_threshold: float = 0.0

    @classmethod
    def from_snapshot(cls, snap: object | None) -> StrategyConfig:
        if snap is None:
            return cls()
        get = snap.get if isinstance(snap, dict) else lambda k, d=None: getattr(snap, k, d)
        return cls(
            title_weight=max(1, min(20, int(get("titleWeight", taxonomy.TITLE_WEIGHT) or taxonomy.TITLE_WEIGHT))),
            body_weight=max(1, min(15, int(get("bodyWeight", taxonomy.BODY_WEIGHT) or taxonomy.BODY_WEIGHT))),
            literal_multiplier=max(1, min(5, int(get("originalTermMultiplier", taxonomy.LITERAL_TERM_MULTIPLIER) or taxonomy.LITERAL_TERM_MULTIPLIER))),
            expanded_multiplier=max(1, min(5, int(get("expandedTermMultiplier", taxonomy.EXPANDED_TERM_MULTIPLIER) or taxonomy.EXPANDED_TERM_MULTIPLIER))),
            max_expanded_terms=max(0, min(12, int(get("maxExpandedTerms", taxonomy.MAX_EXPANDED_TERMS) if get("maxExpandedTerms") is not None else taxonomy.MAX_EXPANDED_TERMS))),
            candidate_limit=max(5, min(50, int(get("candidateLimit", 50) or 50))),
            retrieval_engine=str(get("retrievalEngine", "legacy") or "legacy"),
            embedding_model=str(get("embeddingModel", "hash-ngram-v1") or "hash-ngram-v1"),
            enable_vector_channel=bool(get("enableVectorChannel", True)),
            enable_trigram_channel=bool(get("enableTrigramChannel", True)),
            enable_graph_channel=bool(get("enableGraphChannel", False)),
            rrf_k=max(10, min(120, int(get("rrfK", 60) or 60))),
            rerank_limit=max(1, min(100, int(get("rerankLimit", 20) or 20))),
            score_threshold=max(0.0, float(get("scoreThreshold", 0.0) or 0.0)),
        )


def merge_expansions(
    base: dict[str, list[str]],
    overrides: dict[str, list[str]] | None,
) -> dict[str, list[str]]:
    if not overrides:
        return base
    merged = {k: list(v) for k, v in base.items()}
    for k, terms in overrides.items():
        std = str(k or "").strip()
        if not std or not isinstance(terms, list):
            continue
        existing = merged.setdefault(std, [])
        for raw in terms[:12]:
            t = str(raw or "").strip()
            if t and t != std and t not in existing:
                existing.append(t)
    return merged


@dataclass(frozen=True)
class TermPlan:
    """一次查询使用的词条及其权重系数。"""

    literal: tuple[str, ...]
    expanded: tuple[str, ...]
    fragments: tuple[str, ...] = ()

    @property
    def all_terms(self) -> tuple[str, ...]:
        return self.literal + self.expanded + self.fragments

    def weighted(
        self,
        literal_multiplier: int | None = None,
        expanded_multiplier: int | None = None,
    ) -> list[tuple[str, int]]:
        lit_m = taxonomy.LITERAL_TERM_MULTIPLIER if literal_multiplier is None else literal_multiplier
        exp_m = taxonomy.EXPANDED_TERM_MULTIPLIER if expanded_multiplier is None else expanded_multiplier
        pairs = [(term, lit_m) for term in self.literal]
        pairs.extend((term, exp_m) for term in self.expanded)
        pairs.extend((term, 1) for term in self.fragments)
        return pairs


def build_term_plan(
    keywords: list[str],
    expansions: dict[str, list[str]],
    max_expanded_terms: int | None = None,
) -> TermPlan:
    """分别限制原词、受控扩展和弱召回分词，分词不参与原词计权。"""
    cap = taxonomy.MAX_EXPANDED_TERMS if max_expanded_terms is None else max(0, min(12, int(max_expanded_terms)))
    literal = normalize_search_terms(keywords)
    total_budget = MAX_SEARCH_TERMS + max(0, cap - taxonomy.MAX_EXPANDED_TERMS)
    cap = min(cap, total_budget - len(literal))
    seen = {term.casefold() for term in literal}
    expanded: list[str] = []
    if cap:
        for candidate in (alias.strip() for term in literal for alias in expansions.get(term, [])):
            if not candidate or candidate.casefold() in seen:
                continue
            seen.add(candidate.casefold())
            expanded.append(candidate)
            if len(expanded) == cap:
                break
    fragment_limit = min(taxonomy.MAX_FRAGMENT_TERMS, total_budget - len(literal) - len(expanded))
    fragments = recall_fragments(literal, seen, fragment_limit)
    return TermPlan(literal=tuple(literal), expanded=tuple(expanded), fragments=fragments)


def relevance_expression(
    kind: str,
    plan: TermPlan,
    strategy: StrategyConfig | None = None,
) -> tuple[str, list[str]]:
    """构造相关度表达式（SQL 片段 + 参数）。

    相关度 = Σ_词条 系数 × (标题命中×title_weight + 正文命中×body_weight)
    """
    cfg = strategy or StrategyConfig()
    parts: list[str] = []
    params: list[str] = []
    searchable = taxonomy.SEARCHABLE_COLUMN
    title_expr = taxonomy.collate(taxonomy.SEARCHABLE_TITLE_COLUMN)
    body_expr = taxonomy.collate(searchable)
    term_expr = f"lower({taxonomy.collate('%s')})"
    for term, multiplier in plan.weighted(cfg.literal_multiplier, cfg.expanded_multiplier):
        parts.append(
            f"((CASE WHEN strpos({title_expr}, {term_expr}) > 0 "
            f"THEN {cfg.title_weight} ELSE 0 END)"
            f" + (CASE WHEN strpos({body_expr}, {term_expr}) > 0 "
            f"THEN {cfg.body_weight} ELSE 0 END)) * {multiplier}"
        )
        params.extend([term, term])
    if not parts:
        return "0", []
    return " + ".join(parts), params


def keyword_condition(kind: str, plan: TermPlan) -> tuple[str, list[str]]:
    """构造关键词命中条件（各词条之间是 OR）。"""
    if not plan.all_terms:
        return "", []
    expression = taxonomy.collate(taxonomy.SEARCHABLE_COLUMN)
    predicate = f"strpos({expression}, lower({taxonomy.collate('%s')})) > 0"
    return "(" + " OR ".join(predicate for _ in plan.all_terms) + ")", list(plan.all_terms)


def amount_condition(
    user_lower: float | None,
    user_upper: float | None,
    lower_column: str,
    upper_column: str,
) -> tuple[str, list]:
    """构造价格 / 预算条件（区间重叠语义，与 taxonomy.amount_band_matches 一致）。

    - 记录端价格未知（NULL）→ 不排除；
    - 记录端价格非法（NaN）→ 排除（与 Python 侧 fail closed 行为一致）；
    - 用户给上限 → 记录价格下限高于上限才排除；
    - 用户给下限 → 记录价格上限低于下限才排除。
    """
    if user_lower is None and user_upper is None:
        return "", []

    conditions = [
        f"({lower_column} IS NULL OR {lower_column} <> 'NaN'::numeric)",
        f"({upper_column} IS NULL OR {upper_column} <> 'NaN'::numeric)",
    ]
    params: list = []
    if user_upper is not None:
        conditions.append(
            f"({lower_column} IS NULL OR {lower_column} <= %s)"
        )
        params.append(user_upper)
    if user_lower is not None:
        conditions.append(
            f"({upper_column} IS NULL OR {upper_column} >= %s)"
        )
        params.append(user_lower)
    return "(" + " AND ".join(conditions) + ")", params


def coop_mode_condition(modes: list[str]) -> tuple[str, list[str]]:
    """构造合作方式条件：多个方式是 OR 关系，别名归一后命中任一即可。"""
    if not modes:
        return "", []
    spellings: list[str] = []
    for mode in modes:
        for spelling in taxonomy.resolve_coop_modes(mode):
            if spelling not in spellings:
                spellings.append(spelling)
    if not spellings:
        return "", []
    parts = []
    params: list[str] = []
    coop_expr = taxonomy.collate("coop_mode::text")
    for spelling in spellings:
        parts.append(f"{coop_expr} ILIKE %s ESCAPE E'\\\\'")
        params.append(f"%{escape_like_term(spelling)}%")
    return "(" + " OR ".join(parts) + ")", params


def score_items(
    kind: str,
    items: list[dict],
    plan: TermPlan,
) -> list[float]:
    """按与 SQL 完全一致的模型给候选打分（仅用于同分时的次级排序）。"""
    fields = taxonomy.fields_for(kind)
    scores: list[float] = []
    for item in items:
        title = str(item.get(fields.title_key) or "").lower()
        body = " ".join(
            str(item.get(key) or "").lower() for key in fields.body_keys
        )
        score = 0.0
        for term, multiplier in plan.weighted():
            needle = term.lower()
            if needle in title:
                score += taxonomy.TITLE_WEIGHT * multiplier
            if needle in body:
                score += taxonomy.BODY_WEIGHT * multiplier
        scores.append(score)
    return scores
