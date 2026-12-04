"""独立推荐事实层门面（实现已下沉至 core.recommendation_facts，保持模块向后兼容重导出）。"""

from __future__ import annotations

from core.recommendation_facts import (
    anonymize_user_recommendation_facts,
    backfill_recommendation_facts,
    diff_recommendation_facts,
    extract_valid_card_refs,
    fact_table_exists,
    mark_user_facts_chat_cleared,
    upsert_recommendation_fact,
)

__all__ = [
    "anonymize_user_recommendation_facts",
    "backfill_recommendation_facts",
    "diff_recommendation_facts",
    "extract_valid_card_refs",
    "fact_table_exists",
    "mark_user_facts_chat_cleared",
    "upsert_recommendation_fact",
]
