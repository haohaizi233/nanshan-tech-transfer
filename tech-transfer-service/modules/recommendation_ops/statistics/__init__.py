"""统一 AI 推荐统计数据层（Phase P9-Chart-R1 Batch A/B）。

集中管理：
- 业务时区与自然日半开区间 `[start_at_utc, end_at_utc)`；
- 推荐事实表 `ai_recommendation_fact` 与历史 `ai_chat_turn` 去重群体；
- 有效推荐卡片判定与状态归一化；
- 统计数据质量不变量校验；
- 概览趋势与转化漏斗聚合查询。
"""

from __future__ import annotations

from modules.recommendation_ops.statistics.aggregation import (
    query_ai_funnel_aggregates,
    query_ai_overview_aggregates,
)
from modules.recommendation_ops.statistics.cohort import (
    COMPLETED_STATUSES,
    FAILED_STATUSES,
    TIMEOUT_STATUSES,
    VALID_CARD_SQL_PREDICATE,
    build_attribution_ctes,
    build_unified_cohort_cte,
    detect_cohort_sources,
    effective_completed_sql,
    normalize_status,
    resolve_cohort_source,
)
from modules.recommendation_ops.statistics.data_quality import (
    evaluate_funnel_quality,
    evaluate_overview_quality,
    log_statistics_event,
)
from modules.recommendation_ops.statistics.time_window import (
    BusinessTimeWindow,
    build_business_time_window,
    clamp_window_days,
    resolve_business_tz,
    to_business_day_key,
)

__all__ = [
    "COMPLETED_STATUSES",
    "FAILED_STATUSES",
    "TIMEOUT_STATUSES",
    "VALID_CARD_SQL_PREDICATE",
    "BusinessTimeWindow",
    "build_attribution_ctes",
    "build_business_time_window",
    "build_unified_cohort_cte",
    "clamp_window_days",
    "detect_cohort_sources",
    "effective_completed_sql",
    "evaluate_funnel_quality",
    "evaluate_overview_quality",
    "log_statistics_event",
    "normalize_status",
    "query_ai_funnel_aggregates",
    "query_ai_overview_aggregates",
    "resolve_business_tz",
    "resolve_cohort_source",
    "to_business_day_key",
]
