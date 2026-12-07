"""统一业务自然日时间窗口构造器（Phase P9-Chart-R1 Batch B）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from config import settings


def clamp_window_days(raw_days: Any, default: int = 7) -> int:
    """将统计窗口天数限制在 [1, 90] 范围内。"""
    try:
        val = int(raw_days if raw_days not in (None, "") else default)
    except (TypeError, ValueError):
        val = default
    return max(1, min(90, val))


def resolve_business_tz(tz_name: str | None = None) -> tuple[ZoneInfo, str]:
    """解析业务时区，非法配置时安全回退至 Asia/Shanghai。"""
    candidate = str(tz_name or getattr(settings, "BUSINESS_TIMEZONE", "") or "Asia/Shanghai").strip()
    try:
        tz = ZoneInfo(candidate)
        return tz, getattr(tz, "key", None) or candidate
    except Exception:
        tz = ZoneInfo("Asia/Shanghai")
        return tz, "Asia/Shanghai"


def to_business_day_key(dt: Any, tz: ZoneInfo) -> str:
    """将时间戳转换为业务时区自然日键 YYYY-MM-DD。"""
    if not hasattr(dt, "strftime"):
        return ""
    if getattr(dt, "tzinfo", None) is not None:
        return dt.astimezone(tz).strftime("%Y-%m-%d")
    return dt.replace(tzinfo=UTC).astimezone(tz).strftime("%Y-%m-%d")


@dataclass(frozen=True)
class BusinessTimeWindow:
    """不可变业务自然日统计窗口 `[start_at_utc, end_at_utc)`。"""

    timezone: str
    window_days: int
    start_date: date
    end_date: date
    date_keys: tuple[str, ...]
    labels: tuple[str, ...]
    start_at_utc: datetime
    end_at_utc: datetime
    observed_at_utc: datetime
    metric_basis: str

    def to_metadata(self) -> dict[str, Any]:
        return {
            "windowDays": self.window_days,
            "timezone": self.timezone,
            "dateRange": {
                "start": self.start_date.strftime("%Y-%m-%d"),
                "end": self.end_date.strftime("%Y-%m-%d"),
            },
            "windowStartAt": self.start_at_utc.isoformat(),
            "windowEndAt": self.end_at_utc.isoformat(),
            "observedAt": self.observed_at_utc.isoformat(),
            "metricBasis": self.metric_basis,
        }


def build_business_time_window(
    days: Any = 7,
    *,
    observed_at: datetime | None = None,
    timezone: str | None = None,
    metric_basis: str = "recommendation_created_date",
) -> BusinessTimeWindow:
    """构造统一业务自然日半开区间 `[start_at_utc, end_at_utc)`。

    - 包含当前业务日期 `end_date`；
    - 起始时间为 `start_date` 在业务时区的 00:00:00；
    - 截止时间为 `observed_at`（UTC），严格排除 `>= observed_at` 的未来数据。
    """
    window_days = clamp_window_days(days)
    tz, tz_name = resolve_business_tz(timezone)
    if observed_at is None:
        observed_utc = datetime.now(UTC)
    elif observed_at.tzinfo is None:
        observed_utc = observed_at.replace(tzinfo=UTC)
    else:
        observed_utc = observed_at.astimezone(UTC)

    end_local = observed_utc.astimezone(tz).date()
    start_local = end_local - timedelta(days=window_days - 1)
    start_at_utc = datetime.combine(start_local, time.min, tzinfo=tz).astimezone(UTC)

    date_keys = tuple((start_local + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(window_days))
    labels = tuple((start_local + timedelta(days=i)).strftime("%m-%d") for i in range(window_days))

    return BusinessTimeWindow(
        timezone=tz_name,
        window_days=window_days,
        start_date=start_local,
        end_date=end_local,
        date_keys=date_keys,
        labels=labels,
        start_at_utc=start_at_utc,
        end_at_utc=observed_utc,
        observed_at_utc=observed_utc,
        metric_basis=metric_basis,
    )
