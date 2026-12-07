# 12. Phase P9-Chart 最终验收门禁报告

| 编号 | 验收项 | 状态 | 实际证据 |
|---|---|---|---|
| G01 | 最新代码基线确认 | PASS | `git merge-base --is-ancestor 1ddadaddd1ac1852139b1d8fc371bb0cdcbe8063 HEAD` 返回 `0`（HEAD=`ae6d684`） |
| G02 | SVG 拉伸问题彻底消除 | PASS | `RecommendationOverview.vue` 与 `OverviewView.vue` 已移除固定 `viewBox` SVG，E2E 实测 `svg.trend-svg`/`svg.trend-chart` 数量均为 `0` |
| G03 | 图表引擎按需引入 | PASS | `chartRegistry.js` 仅注册 `LineChart` 与 4 个基础组件；`manifest.json` 证实 `charts-vendor` 仅由图表路由异步加载 |
| G04 | AI 推荐趋势图重构 | PASS | `RecommendationOverview.vue` 已接入 `ChartPanel` + `TrendChart`，并通过 E2E 与多分辨率截图验收 |
| G05 | 后台首页趋势图迁移 | PASS | `OverviewView.vue` 已迁移至 `TrendChart`，旧计算逻辑已删除，JS 体积由 `14.80 kB` 降至 `12.31 kB` |
| G06 | 公共图表组件真实复用 | PASS | `TrendChart.vue` 在 `RecommendationOverview.vue` 与 `OverviewView.vue` 两处真实复用 |
| G07 | 四种序列颜色语义正确 | PASS | 统一由 `chartTheme.js` 维护：`#2F80F7` / `#10B981` / `#F59E0B` / `#EF4444`（虚线） |
| G08 | Y 轴刻度准确 | PASS | `computeNiceScale` 通过 `0,1,2,3,8,10,35,100,1000,100000` 全量单测 |
| G09 | Tooltip 交互正常 | PASS | `buildTrendOption` 配置按日聚合、HTML 转义、`confine: true` 浅色浮层，E2E 悬浮通过 |
| G10 | 图例筛选正常 | PASS | `TrendChart.vue` 支持图例切换、刷新保留与全隐藏提示，E2E 与单测通过 |
| G11 | 7/30/90 天切换正常 | PASS | 7 天全显、30 天抽样、90 天带 `dataZoom`，E2E 切换与竞态测试通过 |
| G12 | 真实空数据状态正确 | PASS | `dataStatus: "empty"` 展示 `ChartEmpty`（截图 `ai-overview-empty-1440x900.png`），无红线覆盖 |
| G13 | 数据库异常状态正确 | PASS | `service.py` 移除 `except Exception: pass`，异常返回 `unavailable` 且不泄漏 DSN/SQL（`test_p9_chart_statistics.py` + `ai-overview-error-1440x900.png`） |
| G14 | 缺失、零值及未采集区分 | PASS | `formatNumber`/`formatRate`/`adaptTrendData` 严格区分 `0`、`null` 与 `collected: false` |
| G15 | 转化漏斗统计口径正确 | PASS | `FunnelChart.vue` 区分同口径群体漏斗与 `rawCounts`，零分母显示 `不可计算`，未采集显示 `尚未采集` |
| G16 | 请求取消与竞态处理正确 | PASS | `useAbortable` 双通道 + `activeLoadSeq` / `trendReqSeq`，单测 18 与 E2E 竞态验证通过 |
| G17 | 响应式布局正常 | PASS | `useChart.js` 接入 `ResizeObserver` + `nanshan-sidebar-settled`，4 种分辨率 × 展开/收起截图通过 |
| G18 | 图表实例无明显泄漏 | PASS | 多次路由切换后离开图表页，`window.__NANSHAN_CHART_INSTANCES__ === 0` |
| G19 | 性能回归测试通过 | PASS | `index.js` gzip 仅 `+0.11 kB`；无图表页零加载 `charts-vendor`；`OverviewView` 导航渲染 `179–213 ms` |
| G20 | 真实浏览器视觉验收通过 | PASS | 11 张真实 Chromium 截图经人工核验，满足 Batch J5 全部标准 |
| G21 | 现有权限和 API 测试通过 | PASS | `test_phase_p4_batch_a.py`、`test_phase_p4_full.py`、`test_p9_chart_statistics.py` 19/19 通过；`OPENAPI_CHECK=PASS` |
| G22 | 全量 CI 门禁通过 | BLOCKED | 本地环境缺少实时 PostgreSQL/Redis 测试库及 Docker daemon，未能本地跑完 GitHub Actions 全量 PG 集成流水线；前端 lint/build/99 单测及后端相关单测/ruff/OpenAPI 均已本地通过 |
| G23 | 工程文档完整 | PASS | `docs/engineering/phase-p9-chart/` 下 `00`–`12` 共 13 份文档及 `screenshots/` 均已交付 |

> [!NOTE]
> **Phase P9-Chart-R1 勘误（2026-12-07）**：
> 基线 `8d3da024b28987fe8c7351f427b0e272e7d2aed3`（CI #236）已 6/6 全绿通过，原文档中的 `G22 CI BLOCKED` 状态已解除；R1 收口后的最新 30 项门禁验收矩阵见 `docs/engineering/phase-p9-chart-r1/11-final-acceptance.md`。
