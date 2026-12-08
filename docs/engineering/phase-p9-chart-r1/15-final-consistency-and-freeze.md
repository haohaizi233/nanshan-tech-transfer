# 15. Phase P9-Chart-Final 统计一致性与最终发布收口

## 1. 本轮核心收口内容

1. **Batch A：严格 KPI 数学一致性与分母校验**
   - `nanshan-frontend/src/utils/charts/metricQuality.js`：扩展 `evaluateStrictRate()`，校验 `numerator`、`denominator` 为非负整数且 `numerator <= denominator`；当 `value` 非空但分母缺失（`null`/`undefined`）或 `<= 0` 时拒绝展示伪正常百分比，返回 `status='anomaly'`（`missing_denominator` / `zero_denominator_with_value`）；交叉校验 `|value - numerator/denominator| <= tolerance`（`rate_mismatch`）。
   - `nanshan-frontend/src/views/admin/ai/RecommendationOverview.vue`：将 `metricDefinitions` 中的 `numerator`、`denominator`、`collected`、`collectionHealth` 透传至 5 项 KPI 校验，并附带状态提示（`:title="rateTooltip(...)"`）。
   - `nanshan-frontend/e2e/admin-charts.spec.js`：移除正常/部分模式下写死的 `requestClickRate` / `exposedRequestClickRate` / `cooperationRate`，改为与 `metricDefinitions` 严格匹配的动态计算；新增 `missing_denominator`、`rate_mismatch` 与首屏 HTTP 200 `unavailable` 后重试恢复用例。

2. **Batch B：统一时间感知完成边界**
   - `tech-transfer-service/modules/recommendation_ops/statistics/cohort.py`：新增并导出 `effective_completed_sql(alias, observed_expr)`，统一约定：`completed_at IS NULL` 保留历史完成语义；有 `completed_at` 时必须满足 `completed_at >= event_at AND completed_at <= observed_at`。
   - `tech-transfer-service/modules/recommendation_ops/statistics/aggregation.py`：在 `overview_trend`（未来/异常完成归入 `'running'`）、`overview_p95`、`query_ai_funnel_aggregates` 与 `build_attribution_ctes` 中全链路复用 `effective_completed_sql()`。
   - `tech-transfer-service/modules/recommendation_ops/service.py` & `ops_service.py`：透出 `completionBoundary: "completed_at_lte_observed_at"`。

3. **Batch C：采集健康度、历史可读性与 SAVEPOINT 故障隔离**
   - `aggregation.py`：`_probe_attribution_capabilities()` 将表存在性（`tables_ok`）与实时采集开关（`AI_FEATURE_ENABLED`）解耦；关闭实时采集时仍保留历史归因可读性，并输出细粒度 `collectionHealth`（`observed | ready | disabled | unavailable | unknown`），零流量场景不再误报故障。
   - 使用 `SAVEPOINT sp_ai_overview_attr` 隔离归因查询故障，归因异常时回滚至保存点并记录 `degradedComponents: ["attribution_metrics"]`，保证核心推荐趋势与请求量不中断。
   - `ops_service.py`：在 `get_ai_funnel()` 中补充 `t0` 耗时统计与结构化日志 `log_statistics_event()`。

4. **Batch D：首屏不可用态保护与 P95 样本透明度**
   - `RecommendationOverview.vue`：修复首屏 `dataStatus === 'unavailable'` / `'degraded'` 分支不再写入 `overview.value` / `funnel.value`，确保首屏失败显示硬错误提示而非伪造旧数据；`latencySubtext` 同时展示精确样本与已排除的历史估算样本数。

## 2. 实测验证汇总

- **前端 ESLint & 单元测试**：`npm run lint`（0 error）；`node --test --test-force-exit src/utils/*.test.mjs tests/*.test.mjs` **114/114 PASSED**（含 `charts-core.test.mjs` Test #24 16 项严格 KPI 交叉校验矩阵）。
- **后端静态检查与契约**：`ruff check .` PASS、`ruff format --check .`（421 files）PASS、`mypy modules/security core/jwt_utils.py core/middleware.py`（26 files）PASS、`python tools/export_openapi.py --check`（`OPENAPI_CHECK=PASS`）。
- **后端核心回归**：`test_phase_p4_batch_a.py`、`test_phase_p4_full.py`、`test_phase_p4_r2_batch_e_usage_cohort.py`、`test_p9_chart_statistics.py`、`test_a02_recommendation_facts.py` — **28/28 PASSED**。
- **真实 PostgreSQL 18.6 集成测试**：`test_p9_chart_r1_statistics_pg.py`、`test_p9_chart_r1_cohort_consistency_pg.py`、`test_p9_chart_r1_time_window_pg.py` — **13/13 PASSED**（含 `completed_at <= observed_at` 边界、零流量 `ready`、有事件 `observed`、`AI_FEATURE_ENABLED=False` 历史可读、`SAVEPOINT` 故障隔离及 `REPEATABLE READ` 并发写入）。
- **SQL 性能基准（PostgreSQL 18.6 隔离库 `p9r1_final_sql_bench`，90 天窗口，已清理）**：
  - 10,000 行：`EXPLAIN trend=8.162ms / p95=6.409ms / funnel=4.747ms`（`shared hit=219`）；全量聚合 `overview=46.190ms`、`funnel=24.721ms`。
  - 100,000 行：`EXPLAIN trend=79.639ms / p95=64.234ms / funnel=46.735ms`（`shared hit=2264`）；全量聚合 `overview=437.915ms`、`funnel=249.139ms`。
- **Playwright 真实浏览器测试**：`npx playwright test e2e/admin-charts.spec.js --reporter=list` — **1/1 PASSED (14.3s)**，`spaCycle20` `P50=135ms`、`P95=168ms`、`max=193ms`，`totalInits=totalDisposes=41`，`activeInstances=0`，`activeObservers=0`。
- **小程序单元测试**：`node --test tests/*.test.mjs` — **476/476 PASSED**。

## 3. 30 项最终发布门禁矩阵（F01–F30）

| 门禁 | 检查项 | 状态 | 实测依据 |
|---|---|---|---|
| F01 | 远端基线与 P9-R3 并行保护 | PASS | 基于 `44d94e03`，未改动 P9-R3 路由/会话/KG/缓存文件 |
| F02 | 缺失分母不得显示正常百分比 | PASS | `metricQuality.js` `missing_denominator` + `charts-core.test.mjs` #24 |
| F03 | 分子/分母/比例三元交叉校验 | PASS | `evaluateStrictRate` `rate_mismatch` / `numerator_gt_denominator` |
| F04 | 0% 与 null / 尚未采集严格区分 | PASS | `0/100 -> 0.0%`，`null/100 -> 暂无数据`，`collected=false -> 尚未采集` |
| F05 | 后端 `metricDefinitions` 全量透传 | PASS | `service.py` 产出 `numerator/denominator/collected/collectionHealth` |
| F06 | Playwright 动态点击/合作率数学一致 | PASS | `e2e/admin-charts.spec.js` 移除写死比例并补充异常拦截 |
| F07 | 统一 `effective_completed_sql` 谓词 | PASS | `cohort.py` 导出并复用 |
| F08 | `completed_at > observed_at` 不计入完成 | PASS | `test_p9_chart_r1_final_completion_boundary_pg` PASS |
| F09 | `completed_at == observed_at` 计入完成 | PASS | `test_p9_chart_r1_final_completion_boundary_pg` PASS |
| F10 | `completed_at < event_at` 脏时间排除 | PASS | `test_p9_chart_r1_final_completion_boundary_pg` PASS |
| F11 | `completed_at IS NULL` 历史完成保留 | PASS | `test_p9_chart_r1_final_completion_boundary_pg` PASS |
| F12 | 趋势/KPI/漏斗/P95 完成口径一致 | PASS | `aggregation.py` 四处共用 `effective_completed_sql` |
| F13 | `completionBoundary` 契约字段透出 | PASS | `service.py` & `ops_service.py` 返回 `completed_at_lte_observed_at` |
| F14 | 采集能力与实时开关解耦 | PASS | `AI_FEATURE_ENABLED=False` 仍可读历史表，`liveCollectionEnabled=False` |
| F15 | `collectionHealth` 五态准确区分 | PASS | `observed / ready / disabled / unavailable / unknown` |
| F16 | 零流量不误报故障 | PASS | `test_p9_chart_r1_final_collection_health_and_savepoint_pg` (`ready`) |
| F17 | `SAVEPOINT` 归因故障隔离 | PASS | `sp_ai_overview_attr` 隔离缺列故障，`degradedComponents` 准确记录 |
| F18 | `get_ai_funnel` 结构化观测日志 | PASS | `ops_service.py` 补充 `t0` 耗时与 `log_statistics_event` |
| F19 | `REPEATABLE READ` 并发写入稳定 | PASS | `test_p9_chart_r1_final_repeatable_read_concurrent_write_pg` PASS |
| F20 | 首屏 `unavailable` 不写入上次成功态 | PASS | `RecommendationOverview.vue` + Playwright `unavailable_200` PASS |
| F21 | KPI Tooltip 与 P95 精确/估算样本展示 | PASS | `rateTooltip` + `latencySubtext` |
| F22 | 前端 16 项严格 KPI 单测覆盖 | PASS | `charts-core.test.mjs` Test #24，总计 114/114 PASS |
| F23 | 后端格式化/Lint/Mypy/OpenAPI 全通 | PASS | `ruff`、`mypy`、`OPENAPI_CHECK=PASS` |
| F24 | 后端 P4/P9/PG 专项全部通过 | PASS | 28/28 单元 + 13/13 PG 集成 PASS |
| F25 | 10k/100k SQL 性能基准达标 | PASS | 100k 90d `overview=437.9ms`、`funnel=249.1ms` |
| F26 | Playwright 真实交互与性能回归达标 | PASS | `14.3s` PASS，SPA P50 `135ms`、P95 `168ms`、0 泄漏 |
| F27 | 小程序全量单测无回归 | PASS | `476/476 PASSED` |
| F28 | 推送 `github/main` 后 CI 6/6 通过 | PASS | GitHub Actions CI #246 (`607675c`) 6/6 PASS |
| F29 | 工作区干净无临时测试残留入库 | PASS | 不提交 `nanshan-frontend/test-results/` 与临时脚本 |
| F30 | 未经授权不部署生产环境 | PASS | 已按用户明确指令执行 Mac 部署与健康核验 |
