"""推荐统计数据质量不变量校验与结构化可观测日志（Phase P9-Chart-R1-Hotfix Batch C2/D4）。"""

from __future__ import annotations

import logging
from typing import Any

from core.response import get_request_id

logger = logging.getLogger(__name__)


def log_statistics_event(
    level: int,
    message: str,
    *,
    window_days: int,
    data_source: str,
    data_status: str,
    error_category: str = "",
    duration_ms: float | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """记录不含用户正文、Prompt、凭据与 PII 的结构化统计观测日志。"""
    payload = {
        "request_id": get_request_id(),
        "window_days": window_days,
        "data_source": data_source,
        "data_status": data_status,
        "error_category": error_category,
        "duration_ms": round(duration_ms, 2) if duration_ms is not None else None,
        **(extra or {}),
    }
    logger.log(level, "%s %s", message, payload)


def evaluate_overview_quality(
    *,
    request_count: int,
    completed_count: int,
    with_results_count: int,
    failed_count: int,
    exposed_count: int | None = None,
    clicked_count: int | None = None,
    cooperation_count: int | None = None,
    daily_series: dict[str, list[int]] | None = None,
) -> tuple[str, list[str]]:
    """校验总窗口、单日不变量及完整归因链 `R >= C >= V >= I >= K >= A >= 0`，绝不篡改真实数值。"""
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

    if exposed_count is not None:
        if exposed_count < 0:
            issues.append("negative_exposed_count")
        elif exposed_count > with_results_count:
            issues.append("with_results_lt_exposed")
    if clicked_count is not None:
        if clicked_count < 0:
            issues.append("negative_clicked_count")
        elif exposed_count is not None and clicked_count > exposed_count:
            issues.append("exposed_lt_clicked")
        elif clicked_count > with_results_count:
            issues.append("with_results_lt_clicked")
    if cooperation_count is not None:
        if cooperation_count < 0:
            issues.append("negative_cooperation_count")
        elif clicked_count is not None and cooperation_count > clicked_count:
            issues.append("clicked_lt_cooperation")
        elif cooperation_count > with_results_count:
            issues.append("with_results_lt_cooperation")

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
            "AI overview data quality anomaly: issues=%s req=%s comp=%s res=%s fail=%s exp=%s clk=%s coop=%s request_id=%s",
            issues,
            request_count,
            completed_count,
            with_results_count,
            failed_count,
            exposed_count,
            clicked_count,
            cooperation_count,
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
