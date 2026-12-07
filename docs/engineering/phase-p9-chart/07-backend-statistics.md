# 07. 后端统计准确性与时区统一（Batch E）

## 1. 修复异常吞噬（`tech-transfer-service/modules/recommendation_ops/service.py`）
- 删除 `get_ai_overview()` 中的 `except Exception: pass`。
- 区分核心查询状态：
  - `to_regclass('ai_chat_turn')` 为空：`dataStatus = "unavailable"`，`unavailableReason = "table_missing"`，`updatedAt = None`；
  - 数据库查询异常：记录带 `request_id` 的结构化异常日志，不向前端透传 DSN/SQL/PII，返回 `dataStatus = "unavailable"`、`unavailableReason = "query_failed"`、`updatedAt = None`，趋势数组返回 `[None, ...]`；
  - 查询成功且 `requestCount == 0`：`dataStatus = "empty"`；
  - 查询成功且 `requestCount > 0`：`dataStatus = "ok"`；
  - 核心查询成功但非核心指标（`get_operational_metrics` 或 `collect_ai_chat_health_cached`）异常：`dataStatus = "partial"` 并在 `degradedComponents` 标明降级项。

## 2. 统一业务时区（`config.py` + `service.py` + `dashboard.py`）
- 在 `Settings` 新增 `BUSINESS_TIMEZONE: str = "Asia/Shanghai"` 并通过 `ZoneInfo` 校验。
- `get_ai_overview()` 与 `dashboard_trend()` 均以配置业务时区计算自然日起止窗口 `window_start_utc`，并在 SQL 中使用 `to_char(created_at AT TIME ZONE %s, 'YYYY-MM-DD')` 分组，解决跨午夜、跨月、跨年边界偏差。

## 3. 查询性能下推与一致性校验
- `get_ai_overview()` 将日聚合与完成态延迟（`AVG` 与 `percentile_disc(0.95)`）下推到 PostgreSQL，不再无界 `fetchall()` 拉取全量 `cards` JSONB 到 Python 内存（同时保留单测 Mock 原始行回退路径）。
- 校验 `requestCount >= completedCount >= withResultsCount`、`requestCount >= failedCount` 及 `completedCount + failedCount <= requestCount`；异常时记录日志并标注 `dataQuality = "inconsistent"`，不钳制或篡改计数。

## 4. 新旧 API 字段对照（向后兼容追加）
| 字段 | 原有/新增 | 说明 |
|---|---|---|
| `windowDays`, `updatedAt`, `metrics`, `trends`, `runtime` | 原有保留 | 保持原有字段结构与类型兼容；异常时 `updatedAt` 为 `None` |
| `dataStatus` | 新增 | `ok` / `empty` / `partial` / `unavailable` |
| `unavailableReason` | 新增 | `null` / `table_missing` / `query_failed` |
| `degradedComponents` | 新增 | 降级非核心子模块列表 |
| `dataQuality` | 新增 | `consistent` / `inconsistent` / `unavailable` |
| `timezone`, `metricBasis`, `dateRange` | 新增 | 业务时区、统计口径（`request_created_date`）、起止日期 |
| `trends.dates` | 新增 | 完整 `YYYY-MM-DD` 业务日期序列 |

> [!NOTE]
> **Phase P9-Chart-R1 勘误（2026-12-07）**：
> `get_ai_overview()` 与 `get_ai_funnel()` 已于 R1 统一迁移至 `modules/recommendation_ops/statistics/`（优先 `ai_recommendation_fact`，兼容去重 `ai_chat_turn`），统一采用业务自然日半开区间 `[start_at_utc, end_at_utc)`、等价有效卡片谓词 `VALID_CARD_SQL_PREDICATE` 与 `completed_at` 耗时口径；缺表时 `requestCount` 已修正为 `null`。详情见 `docs/engineering/phase-p9-chart-r1/02-statistics-cohort-contract.md`。
