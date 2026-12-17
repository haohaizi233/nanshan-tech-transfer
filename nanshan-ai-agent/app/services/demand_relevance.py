"""Verify topic evidence on demand titles and descriptions after broad recall."""

import re
import unicodedata
from collections.abc import Callable

from app.services import retrieval, taxonomy


_GENERIC_TERMS = frozenset({
    "智能", "智慧", "自动化", "管理", "系统", "平台", "技术", "方案", "研发",
    "检测", "识别", "在线", "设备", "需求", "ai", "数据",
})
_CHINESE_PHRASE = re.compile(r"[\u3400-\u9fff]{4,}")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().strip()


def build_demand_relevance(
    keywords: list[str],
    strategy: retrieval.StrategyConfig,
    taxonomy_overrides: dict[str, list[str]] | None,
) -> Callable[[dict], bool]:
    terms = list(dict.fromkeys(word.strip() for word in keywords if word.strip()))
    # Generic modifiers and substrings of a longer term are not independent evidence.
    specific = [
        word for word in terms
        if _normalize(word) not in _GENERIC_TERMS and not any(word != other and word in other for other in terms)
    ]
    terms = specific or terms
    expansions = retrieval.merge_expansions(taxonomy.KEYWORD_EXPANSIONS, taxonomy_overrides)
    plans = []
    for term in terms:
        normalized = _normalize(term)
        aliases = expansions.get(term, [])[:strategy.max_expanded_terms]
        patterns = [
            re.compile(r"(?<![a-z0-9])" + re.escape(value) + r"(?![a-z0-9])")
            if re.fullmatch(r"[a-z0-9]+", value) else re.compile(re.escape(value))
            for value in dict.fromkeys([normalized, *map(_normalize, aliases)])
            if value
        ]
        if _CHINESE_PHRASE.fullmatch(normalized):
            # 「储能电池」可对应「储能电站电池」，保留两端各至少两个字。
            patterns.extend(
                re.compile(f"{normalized[:index]}.{{1,3}}{normalized[index:]}")
                for index in range(2, len(normalized) - 1)
            )
        # Compound Chinese terms often differ by a conjunction or short qualifier.
        # Require several shared trigrams in one field instead of accepting a lone bigram.
        trigrams = frozenset(
            normalized[index:index + 3] for index in range(len(normalized) - 2)
        ) if _CHINESE_PHRASE.fullmatch(normalized) else frozenset()
        plans.append((patterns, trigrams))

    def matches(item: dict) -> bool:
        fields = [_normalize(str(item.get(field) or "")) for field in ("title", "description")]
        hits = 0
        for patterns, trigrams in plans:
            if any(pattern.search(field) for pattern in patterns for field in fields) or (
                trigrams and any(
                    sum(gram in field for gram in trigrams) >= max(2, (len(trigrams) + 1) // 2)
                    for field in fields
                )
            ):
                hits += 1
        return hits >= min(2, len(plans))

    return matches
