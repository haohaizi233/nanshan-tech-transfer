"""推荐统计数据质量不变量校验（Phase P9-Chart-R1 Batch C5/E2）。"""

from __future__ import annotations

import logging
from typing import Any

from core.response import get_request_id

logger = logging.getLogger(__name__)


def evaluate_overview_quality(
    *,
    request_count: int,
    completed_count: int,
    with_results_count: int,
    failed_count: int,
    daily_series: dict[str, list[int]] | None = None,
) -> tuple[str, list[str]]:
    """校验总窗口与单日不变量，绝不篡改真实数值。"""
    issues: list[str] = []

    if request_count < 0 or completed_count < 0 or with_results_count < 0 or failed_count < 0:
        issues.append("negative_count")
    if request_count < completed_count:
        issues.append("request_lt_completed")
    if completed_count < with_results_count:
        issues.append("completed_lt_with_results")
    if request_count < failed_count:
        issues.append("request_lt_failed")
    if (completed_count + failed_count) > request_count:
        issues.append("completed_plus_failed_gt_request")

    if daily_series:
        reqs = daily_series.get("requests") or []
        comps = daily_series.get("completed") or []
        ress = daily_series.get("withResults") or []
        fails = daily_series.get("failed") or []
        day_len = min(len(reqs), len(comps), len(ress), len(fails))
        for idx in range(day_len):
            r, c, w, f = reqs[idx], comps[idx], ress[idx], fails[idx]
            if r < c or c < w or r < f or (c + f) > r:
                issues.append(f"daily_invariant_day_{idx}")
                break

        if (
            sum(reqs) != request_count
            or sum(comps) != completed_count
            or sum(ress) != with_results_count
            or sum(fails) != failed_count
        ):
            issues.append("daily_sum_mismatch_kpi")

    if issues:
        logger.warning(
            "AI overview data quality anomaly: issues=%s req=%s comp=%s res=%s fail=%s request_id=%s",
            issues,
            request_count,
            completed_count,
            with_results_count,
            failed_count,
            get_request_id(),
        )
        return "inconsistent", issues
    return "consistent", []


def evaluate_funnel_quality(stages: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """校验已采集漏斗阶段的单调包含关系，绝不通过 min/max 掩盖异常。"""
    issues: list[str] = []
    prev_key: str | None = None
    prev_count: int | None = None

    for st in stages:
        if not st.get("collected"):
            continue
        cnt = st.get("count")
        if not isinstance(cnt, int) or isinstance(cnt, bool) or cnt < 0:
            issues.append(f"invalid_stage_count:{st.get('key')}")
            continue
        if prev_count is not None and cnt > prev_count:
            issues.append(f"non_monotonic:{prev_key}({prev_count})<{st.get('key')}({cnt})")
        prev_key = str(st.get("key") or "")
        prev_count = cnt

    if issues:
        logger.warning(
            "AI funnel data quality anomaly: issues=%s request_id=%s",
            issues,
            get_request_id(),
        )
        return "inconsistent", issues
    return "consistent", []
