# 09. 测试执行与结果报告（Batch J）

## 1. 前端静态检查与单元测试
- **ESLint**：`npm run lint`（`eslint src`）→ **PASS**（0 errors, 0 warnings）。
- **生产构建**：`npm run build`（`vite build`）→ **PASS**。
- **Node 单元测试**：`node --test src/utils/*.test.mjs tests/*.test.mjs` → **99/99 PASS**（其中 `tests/charts-core.test.mjs` 完整覆盖全零、单日/7/30/90 天、null vs 0、长度不一致、非法值、Nice Scale `0..100000`、跨月/跨年/跨午夜、数据源异常、图例全隐藏、漏斗零分母/未采集、请求竞态共 18 类场景）。

## 2. 后端测试与代码检查
- **Pytest**：`pytest tests/test_p9_chart_statistics.py tests/test_phase_p4_batch_a.py tests/test_phase_p4_full.py -q` → **19/19 PASS**（覆盖真实请求、真实零请求、缺表、查询异常脱敏、部分降级、Asia/Shanghai 跨午夜、7/30/90 窗口、`dashboard_trend` 时区对齐、HTTP 向后兼容）。
- **OpenAPI 契约检查**：`python tools/export_openapi.py --check` → **`OPENAPI_CHECK=PASS`**。
- **Ruff 检查与格式化**：`ruff check` 与 `ruff format --check`（针对本次修改的后端文件）→ **PASS**。

## 3. Playwright 浏览器端到端验收
- **命令**：`npx playwright test e2e/admin-charts.spec.js --reporter=list`（本地 `vite preview` + 隔离路由 Fixture）。
- **覆盖项目**：无图表页面不加载 `charts-vendor`、后台首页与 AI 推荐概览 Canvas 渲染、旧 SVG 移除、6 阶段转化漏斗、Tooltip 悬浮、图例切换与全隐藏恢复、7→90 天快速切换竞态保护、4 种分辨率 × 侧边栏展开/收起、Empty/Error/重试恢复、多次路由切换实例释放检查。

> [!NOTE]
> **Phase P9-Chart-R1 勘误（2026-12-07）**：
> 原报告中的 Mock Cursor 统计测试、仅鼠标悬停的 Tooltip 检查与 `page.goto` 实例泄漏测试已在 R1 全面升级：新增 3 套真实 PostgreSQL 集成测试（7/7 PASS，已纳入 CI 强制门禁）及 100k 行 `EXPLAIN (ANALYZE, BUFFERS)` 验证；`e2e/admin-charts.spec.js` 已升级为真实 Tooltip DOM 断言、3 路 `7->30->90` 竞态、90 天 `dataZoom` 与 20 次真实 SPA 侧边栏导航泄漏检测。详情见 `docs/engineering/phase-p9-chart-r1/06-postgresql-integration.md` 与 `07-browser-interaction-tests.md`。
