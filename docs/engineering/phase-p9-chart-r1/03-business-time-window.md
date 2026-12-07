# 03. 统一业务自然日时间窗口与时区转换

## 1. 后端统一窗口构造（B1 / B2 / B3）

`build_business_time_window(days, *, observed_at=None, timezone=None, metric_basis="recommendation_created_date")`：

- 业务时区默认取 `settings.BUSINESS_TIMEZONE`（默认 `Asia/Shanghai`），非法配置回退 `Asia/Shanghai`；
- 支持 `1..90` 天（标准管理选项 `7` / `30` / `90`）；
- 包含当前业务日期 `end_date`，起始日 `start_date = end_date - timedelta(days=window_days - 1)`；
- `start_at_utc = datetime.combine(start_date, time.min, tzinfo=tz).astimezone(UTC)`；
- `end_at_utc = observed_at_utc`；
- 数据库查询严格采用半开区间 `[start_at_utc, end_at_utc)`（`>= %s AND < %s`），确保未来时间数据不被计入；
- 归因窗口（`attributionWindowDays`）在统一群体内独立计算每个请求完成后的归因截止时间：`LEAST(starts_at + make_interval(days => attr_days), observed_at)`，保留 P4/P5/P7 闭环语义；
- `/admin/ai/overview`、`/admin/ai/funnel` 与 `/admin/dashboard/trend` 均已接入同一窗口构造器。

## 2. API 元数据契约

概览与漏斗各自返回自身窗口元数据：

- `windowDays`、`timezone`、`dateRange: { start, end }`
- `windowStartAt`、`windowEndAt`、`observedAt`
- `updatedAt`（仅在 `ok` / `empty` / `partial` 成功时返回 `observedAt`，失败/缺表时为 `null`）
- `metricBasis`、`dataStatus`、`dataQuality`、`dataQualityIssues`

## 3. 前端业务时区转换（B4）

`nanshan-frontend/src/utils/charts/chartFormatters.js` 的 `formatDateTime()`：

- 使用 `Intl.DateTimeFormat('en-CA', { timeZone, hourCycle: 'h23', ... })` 执行真实时区转换；
- 仅含 `YYYY-MM-DD` 的业务日期原样返回，不做二次 UTC 偏移；
- 覆盖 UTC ISO 8601（`2026-12-07T10:00:00Z`）、带偏移（`2026-12-07T18:00:00+08:00`）、跨年午夜（`2026-12-31T16:00:00Z` → `2027-01-01 00:00:00`）、非法时间（返回 `时间不可用`）与非法时区配置回退。
