# 13. 指标数学定义与 API 契约对照（Phase P9-Chart-R1-Hotfix）

## 1. 同口径推荐群体严格漏斗符号

在统一业务自然日半开区间 `[start_at_utc, end_at_utc)`（默认 `Asia/Shanghai`）内：

- `R` = 总推荐请求数（`ai_recommendation_fact` 优先 + `ai_chat_turn` 去重）
- `C` = 成功完成推荐请求数（`completed / done / succeeded / success`）
- `V` = 存在至少 1 张合法 `achievement` / `demand` 业务卡片的已完成请求数
- `I` = 在归因窗 `[starts_at, LEAST(starts_at + attr_days, observed_at)]` 内至少发生 1 次合法曝光的请求数
- `K` = 在同一归因窗内、同一用户、同一推荐 ID、同一卡片且满足前置曝光（`impression.created_at <= click.created_at`）的合法点击请求数
- `A` = 满足前置曝光与前置严格点击且匹配 `cooperation_intent` 的直接合作归因请求数

满足单调包含不变量：`R >= C >= V >= I >= K >= A >= 0` 且 `C + F <= R`（`F` 为失败与超时合计）。

## 2. 核心 KPI 数学定义

| 指标 | API 字段 | 分子 | 分母 | 分母为 0 / 不可采集 |
|---|---|---:|---:|---|
| 推荐成功率 | `metrics.successRate` | `C` | `R` | `None`（`暂无数据`） |
| 有结果请求占比 | `metrics.withResultsRate` | `V` | `C` | `None`（`暂无数据`） |
| 推荐请求点击率 | `metrics.requestClickRate` | `K` | `R` | `None`（未启用展示 `尚未采集`） |
| 曝光后请求转化率 | `metrics.exposedRequestClickRate` | `K` | `I` | `None`（`暂无数据`） |
| 卡片事件级曝光 CTR | `metrics.impressionClickRate` | - | - | 恒为 `None`（缺少曝光机会级去重，见 `metricDefinitions.impressionClickRate`） |
| 合作对接申请率 | `metrics.cooperationRate` | `A` | `R` | `None`（未启用展示 `尚未采集`） |
| P95 请求完成耗时 | `metrics.p95LatencyMs` | 精确样本 `completed_at - event_at` | `exactLatencySampleCount` | 无精确样本时回退估算样本并标记 `latencyDataStatus="estimated_only"` |

## 3. 新增响应元数据（向后兼容扩展）

- `cohortSource`: `"complete" | "fact_only" | "legacy_only" | "unavailable"`
- `snapshotIsolation`: `"repeatable_read" | "cursor_default" | "unavailable"`
- `metricDefinitions`: 各比率指标的 `basis`、`numerator`、`denominator`、`collected`
- `latencyBasis`: `"request_completion"`、`latencySampleCount`、`exactLatencySampleCount`、`estimatedLatencySampleCount`、`latencyDataStatus`
- `impressionCollected`、`clickCollected`、`cooperationCollected`、`collectionStatus`
