"""Verify query topics against published record content after broad recall."""

import re
import unicodedata
from collections.abc import Callable

from app.services import retrieval, taxonomy


_GENERIC_TERMS = frozenset({
    "智能", "智慧", "自动化", "管理", "系统", "平台", "技术", "方案", "研发",
    "检测", "识别", "在线", "设备", "需求", "ai", "数据",
})
_CHINESE_PHRASE = re.compile(r"[\u3400-\u9fff]{4,}")
_OBJECT_AND_ACTION = re.compile(r"([\u3400-\u9fff]{3,}?)(检测|识别|监测|评估|预警|定位|控制|分拣)")
_SENTENCE_BREAK = re.compile(r"[。！？；!?;\n]+")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().strip()


def build_topic_relevance(
    keywords: list[str],
    strategy: retrieval.StrategyConfig,
    taxonomy_overrides: dict[str, list[str]] | None,
    *,
    kind: str,
    mode: str | None,
) -> Callable[[dict], bool]:
    terms = list(dict.fromkeys(_normalize(word) for word in keywords if word.strip()))
    # Generic modifiers and substrings of a longer term are not independent evidence.
    specific = [
        word for word in terms
        if word not in _GENERIC_TERMS and not any(word != other and word in other for other in terms)
    ]
    if mode is None:
        terms = specific or terms
    expansions = {
        _normalize(word): aliases
        for word, aliases in retrieval.merge_expansions(taxonomy.KEYWORD_EXPANSIONS, taxonomy_overrides).items()
    }
    plans = []
    for term in terms:
        aliases = expansions.get(term, [])[:strategy.max_expanded_terms]
        patterns = [
            re.compile(r"(?<![a-z0-9])" + re.escape(value) + r"(?![a-z0-9])")
            if re.fullmatch(r"[a-z0-9]+", value) else re.compile(re.escape(value))
            for value in dict.fromkeys([term, *map(_normalize, aliases)])
            if value
        ]
        if _CHINESE_PHRASE.fullmatch(term):
            # 「储能电池」可对应「储能电站电池」，保留两端各至少两个字。
            patterns.extend(
                re.compile(f"{term[:index]}.{{1,3}}{term[index:]}")
                for index in range(2, len(term) - 1)
            )
        object_and_action = _OBJECT_AND_ACTION.fullmatch(term)
        if object_and_action:
            subject, action = object_and_action.groups()
            gap = r"[^。！？；\n]{0,12}"
            patterns.append(re.compile(f"{subject}{gap}{action}|{action}{gap}{subject}"))
        # Compound Chinese terms often differ by a conjunction or short qualifier.
        # Require several shared trigrams in one field instead of accepting a lone bigram.
        trigrams = frozenset(
            term[index:index + 3] for index in range(len(term) - 2)
        ) if _CHINESE_PHRASE.fullmatch(term) else frozenset()
        plans.append((patterns, trigrams, object_and_action.group(2) if object_and_action else ""))

    required = len(plans) if mode == "all" else min(1 if mode == "any" else 2, len(plans))
    source_fields = (
        ("title", "description") if kind == "demand"
        else ("title", "tech_intro", "application_fields", "innovation_points")
    )

    def matches(item: dict) -> bool:
        fields = [
            sentence
            for field in source_fields
            for sentence in _SENTENCE_BREAK.split(_normalize(str(item.get(field) or "")))
            if sentence
        ]
        hits = 0
        for patterns, trigrams, action in plans:
            if any(pattern.search(field) for pattern in patterns for field in fields) or (
                trigrams and any(
                    action in field and sum(gram in field for gram in trigrams) >= max(2, (len(trigrams) + 1) // 2)
                    for field in fields
                )
            ):
                hits += 1
        return hits >= required

    return matches
