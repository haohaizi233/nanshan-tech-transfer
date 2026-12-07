# 11. 实际修改文件清单与已知遗留风险

## 1. 实际修改与新增文件清单
### 前端（`nanshan-frontend/`）
- `package.json`、`package-lock.json`：新增 `echarts@^6.1.0`
- `vite.config.js`：配置 `charts-vendor` 与 `kg-vendor` 异步分包
- `src/utils/charts/`：`chartTheme.js`、`chartRegistry.js`、`chartFormatters.js`、`chartDataAdapter.js`、`chartOptions.js`
- `src/composables/useChart.js`
- `src/components/charts/`：`BaseChart.vue`、`ChartPanel.vue`、`ChartSkeleton.vue`、`ChartEmpty.vue`、`ChartError.vue`、`TrendChart.vue`、`FunnelChart.vue`
- `src/views/admin/ai/RecommendationOverview.vue`
- `src/views/admin/OverviewView.vue`
- `tests/charts-core.test.mjs`
- `e2e/admin-charts.spec.js`

### 后端（`tech-transfer-service/`）
- `config.py`：新增 `BUSINESS_TIMEZONE` 配置
- `modules/recommendation_ops/service.py`：重构 `get_ai_overview()` 异常处理、SQL 聚合、业务时区与一致性检查
- `modules/admin/dashboard.py`：对齐 `dashboard_trend()` 业务时区与自然日窗口边界
- `tests/test_p9_chart_statistics.py`

## 2. 已知遗留风险与后续建议
1. **本地开发 `.env` 指向远端数据库不可直连**：本次后端单元测试通过 Mock Cursor 与 TestClient 验证，未能在当前机器直连远程 PostgreSQL 执行真实 SQL 回归；需在 CI PostgreSQL 服务或可连库环境运行全量集成测试。
2. **`RecommendationOverview.vue` 路由级 KeepAlive**：当前 `AdminLayout.vue` 的 `KEEP_ALIVE_NAMES` 尚未包含 `RecommendationOverview`，若未来将其加入 KeepAlive 缓存，需同步确认 `useChart.js` 的 `onActivated`/`onDeactivated` 行为与后台刷新策略。
3. **合作归因阶段采集**：当前后端 `funnel` 的 `cooperation` 阶段尚未接入生产归因闭环，前端已按契约如实展示「尚未采集」。

> [!NOTE]
> **Phase P9-Chart-R1 勘误（2026-12-07）**：
> 原遗留风险中的「尚未执行真实 PostgreSQL 集成查询」「Tooltip/实例泄漏断言不足」「双数据源口径差异」均已在 Phase P9-Chart-R1 闭环解决。更新后的剩余风险见 `docs/engineering/phase-p9-chart-r1/10-residual-risks.md`。
