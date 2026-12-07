# 12. P9-Chart-R1-Hotfix 缺陷复现与根因解决报告

## 1. CI #241 / #242 三个旧 P4 回归失败根因与修复

1. **`tests/test_phase_p4_batch_a.py::test_ai_overview_honest_nulls_and_records`**
   - **现象**：`assert None == 0`
   - **根因**：旧测试 `_EmptyCursor` 对 `to_regclass` 返回 `None`（模拟缺表），同时旧契约错误地将缺表 `requestCount` 置为 `0`。R1 修正缺表返回 `None` 与 `unavailable` 后暴露该语义混淆。
   - **修复**：在测试中明确拆分「表存在但零请求 → `dataStatus="empty"`, `requestCount=0`」与「必要表缺失 → `dataStatus="unavailable"`, `requestCount=None`」，保留 `requestCount=None` 生产契约。

2. **`tests/test_phase_p4_full.py::test_recommendation_ops_strategy_taxonomy_lab_and_feedback`**
   - **现象**：`assert 0 == 1`
   - **根因**：旧 `_SeqCursor` 仍按逐条读取 `ai_chat_turn` 返回单行，而新统计层采用 `to_regclass` 探测与 `GROUP BY 1, 2, 3` 聚合；同时未 mock `health_diagnostics.collect_ai_chat_health_cached`。
   - **修复**：更新 `_one` / `_all` 响应新 SQL 聚合契约并 mock 健康探针，保留全部策略、词库、实验室、反馈与评测样本业务断言。

3. **`tests/test_phase_p4_r2_batch_e_usage_cohort.py::test_e08_to_e12_cohort_funnel_excludes_non_cohort_clicks_and_preserves_zero`**
   - **现象**：`AssertionError: assert 'degraded' == 'ok'`
   - **根因**：旧 `_Cur.execute()` 对每条 SQL 断言 `WITH bounds AS`，在 `to_regclass()` 探测时即抛出异常。
   - **修复**：允许 `_Cur` 响应 `to_regclass()` 探测，保留全部 `WITH bounds AS`、窗口、前置曝光、前置点击、零曝光 `collected=True` 及独立点击 `rawCounts` 断言。

4. **移除生产代码对 `unittest.mock` 的特殊识别（Batch A3）**
   - 移除 `statistics/cohort.py` `_regclass_exists()` 中 `type(fetchone).__module__.startswith("unittest.mock")` 特殊分支，生产代码仅依赖标准游标接口。

## 2. 统一点击率、KPI 质量治理、数据源降级与 P95 语义

- **统一请求点击率与曝光后请求转化率（Batch B）**：移除 `get_ai_overview()` 对旧 `modules/analytics/service.py::get_operational_metrics()`（`NOW() - N 天` + `turnId` 关联）的依赖，改为复用 `build_attribution_ctes()`，统一产出 `requestClickRate = K/R`、`exposedRequestClickRate = K/I`、`impressionClickRate = None`（事件级去重未采集）及 `metricDefinitions`。
- **KPI 数据质量治理（Batch C）**：复现并修复 `113.1%` 异常比例展示问题，新增 `metricQuality.js::evaluateStrictRate()`，越界（`< 0` 或 `> 1`）展示 `数据异常` 且不 clamp。
- **数据源降级与快照一致性（Batch D / F）**：新增 `cohortSource`（`complete` / `fact_only` / `legacy_only` / `unavailable`），单数据源降级返回 `dataStatus="partial"`；结合 `settings.AI_FEATURE_ENABLED` 与表存在性判定采集能力；在真实 psycopg2 连接启用 `REPEATABLE READ READ ONLY` 快照隔离。
- **P95 耗时语义（Batch E）**：分离精确样本（`completed_at`）与历史估算样本（`legacy_updated_at`），暴露 `latencyBasis="request_completion"`、`exactLatencySampleCount`、`estimatedLatencySampleCount`、`latencyDataStatus`。
