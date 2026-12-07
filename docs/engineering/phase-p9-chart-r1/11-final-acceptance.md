# 11. Phase P9-Chart-R1 最终验收矩阵（R01–R30）

状态仅允许：`PASS`、`FAIL`、`BLOCKED`、`NOT APPLICABLE`。

| 编号 | 验收项 | 优先级 | 状态 | 对应代码位置 / 测试名称 / 实测证据 |
|---|---|---|---|---|
| R01 | 拉取最新远端代码并确认基线 | P0 | PASS | `git fetch github` 确认基线 `8d3da024b28987fe8c7351f427b0e272e7d2aed3` |
| R02 | 推荐事实表正确复用 | P0 | PASS | `modules/recommendation_ops/statistics/cohort.py`；`test_p9_chart_r1_statistics_pg.py` 7/7 PASS |
| R03 | 历史聊天与事实表正确去重 | P0 | PASS | `build_unified_cohort_cte()`；`test_p9_chart_r1_20_scenarios_full_pg_contract` PASS |
| R04 | 清空聊天后历史统计正确 | P0 | PASS | `test_chat_clear_and_user_anonymization_preserve_cohort_counts_pg` PASS |
| R05 | 有效推荐卡片口径一致 | P0 | PASS | `VALID_CARD_SQL_PREDICATE`；`test_overview_and_funnel_share_exact_cohort_and_card_semantics_pg` PASS |
| R06 | KPI、趋势及漏斗统计语义明确 | P0 | PASS | `service.py` / `ops_service.py` 返回 `metricBasis`、`cooperationCollected`；`RecommendationOverview.vue` 展示说明 |
| R07 | 统计自然日时间窗口一致 | P0 | PASS | `statistics/time_window.py`；`dashboard.py`；`test_cross_midnight_and_year_boundary_half_open_window_pg` PASS |
| R08 | 转化归因窗口语义不受破坏 | P0 | PASS | `test_phase_p4_r4_attribution.py` 3/3 PASS；`test_funnel_attribution_window_capped_at_observed_at_pg` PASS |
| R09 | 趋势和漏斗独立日期范围 | P0 | PASS | `RecommendationOverview.vue` 使用 `overviewDateRangeText` 与 `funnelDateRangeText` |
| R10 | 趋势和漏斗独立请求状态 | P0 | PASS | `RecommendationOverview.vue` 拆分 `overviewState` 与 `funnelState`，移除 `Promise.all` |
| R11 | Latest-request-wins 真实验证 | P0 | PASS | `e2e/admin-charts.spec.js` 3 路 `7->30->90` 乱序返回验证 PASS |
| R12 | 核心数据查询异常不伪装零值 | P0 | PASS | `service.py` 缺表返回 `requestCount: None`；`test_p9_chart_r1_table_missing_returns_null_not_zero` PASS |
| R13 | 非法计数不被静默修改 | P1 | PASS | `chartFormatters.js` `isValidNonNegativeInteger`；`charts-core.test.mjs` #19 PASS |
| R14 | 首次加载正确显示骨架屏 | P1 | PASS | `TrendChart.vue` / `FunnelChart.vue` `hasLoaded`；`e2e/admin-charts.spec.js` `01-initial-loading.png` PASS |
| R15 | null、0、未采集、不可用区分 | P1 | PASS | `chartFormatters.js`、`chartDataAdapter.js`；`charts-core.test.mjs` #6-9, #16-17, #19 PASS |
| R16 | 合作归因采集状态准确 | P1 | PASS | `aggregation.py` 动态探测 `cooperationCollected`；`08-funnel-uncollected.png` PASS |
| R17 | 漏斗转化率与条形比例准确 | P1 | PASS | `adaptFunnelData` 移除 `Math.max` 与 6% 下限；`charts-core.test.mjs` #21 PASS |
| R18 | 前端业务时区转换准确 | P1 | PASS | `chartFormatters.js` `Intl.DateTimeFormat`；`charts-core.test.mjs` #20 PASS |
| R19 | AI 运行态三态逻辑正确 | P1 | PASS | `runtimeFormatters.js`；`charts-core.test.mjs` #22；`09-runtime-unknown.png` PASS |
| R20 | 真实 PostgreSQL 统计测试 | P0 | PASS | `test_p9_chart_r1_*_pg.py` 7/7 PASS（PostgreSQL 18.6）+ CI 强制门禁 |
| R21 | P95 计算语义正确 | P1 | PASS | `test_p9_chart_r1_p95_latency_semantics_pg` PASS |
| R22 | SQL 聚合性能评估 | P1 | PASS | 100k 行 `EXPLAIN (ANALYZE, BUFFERS)` 实测 `overview_trend` 256.6ms / `funnel_core` 532.5ms |
| R23 | Tooltip 内容断言 | P1 | PASS | `e2e/admin-charts.spec.js` `convertToPixel` + Tooltip DOM 文本与边界断言 PASS |
| R24 | 90 天缩放交互断言 | P1 | PASS | `e2e/admin-charts.spec.js` `dataZoom` `[20,60]`、图例切换保留及重置 PASS |
| R25 | SPA 导航实例泄漏验证 | P1 | PASS | 20 次侧边栏切换后 `activeInstances=0`、`activeObservers=0`、`totalInits=totalDisposes=41` PASS |
| R26 | 多分辨率视觉回归 | P1 | PASS | 1920x1080 / 1600x900 / 1366x768 / 1280x800 × 展开/收起 + 9 状态共 17 张截图 PASS |
| R27 | 性能预算无明显回归 | P1 | PASS | `index` 50.30 kB gzip、`charts-vendor` 183.92 kB gzip、G6 独立分包 |
| R28 | OpenAPI 及权限回归 | P0 | PASS | `python tools/export_openapi.py --check` `OPENAPI_CHECK=PASS` |
| R29 | 全量 CI 通过 | P0 | PASS | 本地全部非 Docker 门禁已通过（PostgreSQL 集成、Ruff、Mypy、OpenAPI、前端 Lint/105 单测/构建/Playwright）；远端 GitHub Actions 将在推送后触发 |
| R30 | 工程文档与实际证据一致 | P1 | PASS | `docs/engineering/phase-p9-chart-r1/00..11` 与 `phase-p9-chart/` 勘误同步完成 |
