# 01 — 代码审查遗留问题闭环清单

| 问题编号 | 审查发现 | 修复位置 | 验证证据 | 状态 |
| --- | --- | --- | --- | --- |
| P0-01 | 6 个 KeepAlive 页面缺少完整激活/停用/失效治理 | `src/composables/useAdminPageLifecycle.js`、`AchievementView.vue`、`RequirementView.vue`、`InstitutionView.vue`、`UserView.vue`、`CooperationView.vue`、`CapitalView.vue` | `tests/page-lifecycle-and-race.test.mjs` | 已闭环 |
| P0-01 (Authz) | `isSnapshotEqual` 未比较 `dataScope`/`organizationIds`/`roleCode`，KeepAlive 未绑定安全边界 | `src/utils/adminAccess.js`、`src/layouts/AdminLayout.vue` | `tests/admin-access-perf.test.mjs` | 已闭环 |
| P0-02 | 请求代次未真正接入业务调用链，旧请求 `finally` 可清除新 `loading` | `src/api/useAbortable.js`、`src/composables/useAdminListPage.js`、`OverviewView.vue`、`RecommendationRecords.vue`、`AiRuntimeMonitor.vue`、`SystemOverview.vue`、`KnowledgeGraphView.vue` 及 6 个列表页 | `tests/page-lifecycle-and-race.test.mjs` | 已闭环 |
| P0-03 | `refreshAccessToken()` 写入 `localStorage` 前无代次校验，跨会话竞态可能复活旧 Token | `src/api/client.js`、`src/stores/auth.js` | `tests/session-refresh-security.test.mjs` | 已闭环 |
| P1-01 | SWR 只更新 Map 不通知页面；失效后旧请求可回填缓存；写操作未触发失效 | `src/api/adminQueryCache.js`、`src/utils/adminEvents.js`、`OverviewView.vue` 及 10 个业务/系统管理页 | `tests/admin-query-cache.test.mjs` | 已闭环 |
| P1-02 | `AdminSidebar` 与 `router.beforeEach` 产生双导航 ID；`afterEach` 未处理 failure；`navMarks` 未清理 | `src/utils/adminNavigation.js`、`src/router/index.js`、`src/components/layout/AdminSidebar.vue`、`src/utils/adminPerfMonitor.js`、`src/router/routeLoaders.js` | `tests/navigation-state-machine.test.mjs` | 已闭环 |
| P1-03 | 通知轮询卸载后仍可能重排定时器；事件刷新在途时被静默丢弃 | `src/layouts/AdminLayout.vue`、`src/utils/adminEvents.js` | 代码审计 + `AdminLayout.vue` 生命周期门禁 | 已闭环 |
| P1-04 | `formOptionsLoaded` 提前置 `true` 导致失败不可重试；用户选项硬截断 | `src/composables/useFormOptionsLoader.js`、`AchievementView.vue`、`RequirementView.vue` | `tests/form-options-and-polling.test.mjs` | 已闭环 |
| P1-05 | SmartTable `rowSignature` 过粗；colgroup 插入可触发自测量；listener 卸载不够彻底；侧栏固定 220ms 定时器 | `src/components/SmartTable.vue`、`src/layouts/AdminLayout.vue` | `tests/smart-table-layout.test.mjs` + Benchmark 布局计数 | 已闭环 |
| P1-06 | `applyInteractionState` 全量扫描节点/边；缺少串行渲染调度；知识图谱 Tab 失败不可重试；P95 退化 | `src/utils/knowledge-graph/graphRenderScheduler.js`、`src/composables/knowledge-graph/useGraphRenderer.js`、`src/api/knowledgeGraph.js`、`KnowledgeGraphView.vue` | `tests/knowledge-graph-perf.test.mjs` + `r1-kg-scale.json` | 已闭环 |
| P2-01 | `/assets/` 无条件设 `immutable`；Chunk 自愈全会话仅一次 | `tech-transfer-service/app.py`、`nanshan-frontend/vite.config.js`、`nanshan-frontend/src/router/index.js` | `tests/test_static_asset_caching.py` | 已闭环 |
| P2-02 | Benchmark Mock 路径/字段与真实 OpenAPI 存在偏差且缺少未匹配检查；E2E 依赖 `networkidle` | `nanshan-frontend/scripts/admin-perf-bench.mjs`、`nanshan-frontend/e2e/admin-performance.spec.js` | `r1-*.json` 全部 `unmatchedPaths = []` | 已闭环 |
