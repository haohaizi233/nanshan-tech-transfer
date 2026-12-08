# 14. 最终发布门禁与实测证据（Phase P9-Chart-R1-Hotfix）

## 1. 实测验证汇总

- **后端单元测试（含 3 个 P4 回归）**：`test_phase_p4_batch_a.py`、`test_phase_p4_full.py`、`test_phase_p4_r2_batch_e_usage_cohort.py`、`test_p9_chart_statistics.py`、`test_a02_recommendation_facts.py` — **28/28 PASSED**；
- **真实 PostgreSQL 18.6 集成测试**：`test_p9_chart_r1_statistics_pg.py`（5 项）、`test_p9_chart_r1_cohort_consistency_pg.py`（3 项）、`test_p9_chart_r1_time_window_pg.py`（2 项）、`test_phase_p4_r4_attribution.py`（3 项）— **13/13 PASSED**；
- **SQL 性能回归（PostgreSQL 18.6 隔离库 100,000 行 90 天窗口）**：
  - `overview_trend`: `312.342 ms`（`shared hit=2285`，0 临时文件）
  - `overview_p95`: `112.840 ms`（`shared hit=2285`，0 临时文件）
  - `overview_attr`: `328.012 ms`（10k 行仅 `21.339 ms`）
- **静态检查与契约**：`ruff check .`、`ruff format --check .`（421 files）、`mypy modules/security core/jwt_utils.py core/middleware.py`（26 files）、`python tools/export_openapi.py --check`（`OPENAPI_CHECK=PASS`）；
- **前端检查**：`npm run lint`、`node --test` **112/112 PASSED**、`npm run build` PASS；
- **Playwright 真实交互测试**：`e2e/admin-charts.spec.js` **1/1 PASSED (28.5s)**，覆盖真实鼠标拖动 90 天滑块缩放（左/右/平移）、Tooltip 联动、异常 KPI（`120%`/`113.1%`/`-5%`/`null`/`0.0%`）、7d→90d 独立失败与 HTTP 200 `unavailable` 刷新保留旧数据、20 次真实 SPA 导航（`P50=425ms`、`P95=690ms`、`activeInstances=0`、`activeObservers=0`、`totalInits=totalDisposes=41`）。

## 2. 26 项最终收口门禁矩阵（H01–H26）

| 门禁 | 内容 | 优先级 | 状态 | 实测依据 |
|---|---|---|---|---|
| H01 | 最新远端基线确认 | P0 | PASS | `a6ded096f2f0d65a3c8b1466f18f06aa5b6a331e` |
| H02 | 三个旧 P4 回归问题全部解决 | P0 | PASS | 3 个测试文件全部通过（28/28） |
| H03 | 生产代码不依赖 Mock 特殊判断 | P1 | PASS | `cohort.py` 已移除 `unittest.mock` 判定 |
| H04 | 请求点击率统一统计口径 | P0 | PASS | `service.py` + `aggregation.py` 产出 `K/R` |
| H05 | 曝光转化率数学定义准确 | P0 | PASS | `exposedRequestClickRate = K/I`，`impressionClickRate = None` |
| H06 | 重复点击正确去重 | P0 | PASS | `test_p9_chart_r1_click_dedup_foreign_user_and_feature_disabled_pg` PASS |
| H07 | 曝光、点击、合作严格归因 | P0 | PASS | `build_attribution_ctes()`；`test_phase_p4_r4_attribution.py` 3/3 PASS |
| H08 | KPI 异常比例明确识别 | P0 | PASS | `metricQuality.js` + `admin-charts.spec.js` G3 PASS |
| H09 | 缺失分母不产生错误比例 | P0 | PASS | `evaluateStrictRate` + `test_p9_chart_statistics.py` PASS |
| H10 | 真实 0、null、未采集区分 | P0 | PASS | `test_phase_p4_batch_a.py` + `charts-core.test.mjs` #23 PASS |
| H11 | 事实表及聊天表降级状态正确 | P1 | PASS | `test_single_source_degradation_legacy_only_and_fact_only_pg` PASS |
| H12 | 采集能力与表存在性明确区分 | P1 | PASS | `_probe_attribution_capabilities`；`AI_FEATURE_ENABLED=False` PG 测试 PASS |
| H13 | P95 耗时定义明确 | P1 | PASS | `latencyBasis="request_completion"`，UI 展示「P95 请求完成耗时」 |
| H14 | 真实与估算耗时样本区分 | P1 | PASS | `test_p9_chart_r1_estimated_latency_and_future_completed_exclusion_pg` PASS |
| H15 | 统计快照边界明确 | P1 | PASS | `REPEATABLE READ READ ONLY` + `[start_at_utc, end_at_utc)` + `observedAt` |
| H16 | 真实 PostgreSQL 专项全部通过 | P0 | PASS | 13/13 PG 集成测试全部 PASS |
| H17 | 真实鼠标缩放测试通过 | P1 | PASS | `e2e/admin-charts.spec.js` 真实鼠标拖动左/右手柄与选区平移 PASS |
| H18 | Tooltip 与缩放联动正确 | P1 | PASS | `e2e/admin-charts.spec.js` Tooltip DOM 断言 + 图例保持缩放 PASS |
| H19 | 独立请求失败及迟到响应正确 | P0 | PASS | `RecommendationOverview.vue` + `e2e/admin-charts.spec.js` G4 & 3-way race PASS |
| H20 | SPA 实例与观察器资源回收 | P1 | PASS | 20x SPA 导航后 `activeInstances=0`、`activeObservers=0`、`totalInits=totalDisposes=41` |
| H21 | P9 性能预算无明显回归 | P1 | PASS | 前端包体积与 SPA P50/P95（425ms/690ms）达标 |
| H22 | OpenAPI 及旧客户端兼容 | P0 | PASS | `python tools/export_openapi.py --check` `OPENAPI_CHECK=PASS` |
| H23 | 全量后端回归测试通过 | P0 | PASS | GitHub Actions CI #243 (`9b009a1b`) `full-regression` 2968 passed (87.56%) |
| H24 | 全量前端回归测试通过 | P0 | PASS | ESLint + 112 单测 + Vite 构建 + Playwright E2E 全部 PASS |
| H25 | 最新 GitHub Actions 6/6 通过 | P0 | PASS | GitHub Actions CI #243 (`9b009a1b1907e1866596107352d8b097450f60ca`) 6/6 PASS |
| H26 | 最终报告与实际证据一致 | P0 | PASS | 全部实测输出、文件与契约已如实记录 |
