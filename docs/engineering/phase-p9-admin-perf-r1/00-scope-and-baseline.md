# Phase P9-R1：范围与基线（Scope & Baseline）

## 1. 任务背景与基线

- 仓库：`haohaizi233/nanshan-tech-transfer`
- 上一轮验收基准：`main / 1ddadad`（`1ddadaddd1ac1852139b1d8fc371bb0cdcbe8063`）
- 本轮执行分支：`main`（在 `1ddadad` 之上按 5 个独立可验证提交推进）
- 前端工程：`nanshan-frontend`（Vue 3.5 + Pinia + Vue Router 4 + AntV G6 5.1.1 + Vite 8.2.2）
- 后端工程：`tech-transfer-service`（FastAPI + PostgreSQL + Redis）

## 2. 本轮治理范围

本轮围绕 Phase P9-ADMIN-PERF 独立代码审查暴露的隐患及退化项展开生产级收口：

| 编号 | 类别 | 核心目标 |
| --- | --- | --- |
| P0-01 | 生命周期与缓存安全 | 统一 KeepAlive 页面生命周期（`useAdminPageLifecycle.js`），6 个高频列表页全量接入；权限/数据范围变化驱动 `authorizationEpoch` 重建 KeepAlive 边界 |
| P0-02 | 请求竞态治理 | `useAbortable.js` 多通道隔离与 `runDetailed()`；`useAdminListPage.js` 与主要业务页全量接入 latest-request-wins |
| P0-03 | 会话与刷新安全 | `client.js` 引入 `sessionGeneration` 与 `sessionIdentity`，`refreshAccessToken()` 前后双重校验及按会话隔离 single-flight，联动 Pinia `auth.js` |
| P1-01 | 查询缓存一致性 | `adminQueryCache.js` 实现响应式 SWR（`createQueryObserver`）、硬过期 `hardTtlMs`、`cacheGeneration`/`tagGenerations`、内存上限与写操作精确失效 |
| P1-02 | 导航状态机竞态 | 统一 `Navigation ID` 所有权（`adoptOrBeginNavigation`）、`afterEach` failure 区分、模块重复点击修复、性能标记清理与空闲预加载退让 |
| P1-03 | 全局通知轮询 | `AdminLayout.vue` 轮询增加 `disposed`、`pollingGeneration`、`AbortController`、尾随刷新合并及会话重置 |
| P1-04 | 表单选项重试 | `useFormOptionsLoader.js` 显式状态机，失败可重试、支持用户远程关键词搜索 |
| P1-05 | SmartTable 补丁 | 强化 `rowSignature`、新行属性必刷新、MutationObserver 自变更过滤、listener 幂等清理及 `transitionend` 侧栏过渡 |
| P1-06 | 知识图谱增量与长尾 | 真正差量 `computeInteractionStateDelta`、串行 `createSerialRenderScheduler`、大图动画降级与 LOD、可重试 Tab 加载 |
| P2-01 | 静态缓存与 Chunk 自愈 | `app.py` 严格限制 `immutable` 至内容 Hash 构建产物；`router/index.js` 按构建版本有界自愈 |
| P2-02 | 真实性能回归体系 | 修复 `admin-perf-bench.mjs` 契约并新增未匹配 API 严格校验、分阶段耗时、多延迟/4x CPU、图谱规模与内存稳定性测量，完善 `admin-performance.spec.js` |

## 3. 三组基线对照说明

- **优化前基线（Baseline）**：`docs/engineering/phase-p9-admin-perf/evidence/baseline.json` 与 `baseline-throttled.json`
- **P9 首轮结果（P9）**：`docs/engineering/phase-p9-admin-perf/evidence/after.json` 与 `after-throttled.json`
- **本轮收口结果（P9-R1）**：`docs/engineering/phase-p9-admin-perf-r1/evidence/r1-normal.json`、`r1-throttled.json`、`r1-latency100.json`、`r1-latency1000.json`、`r1-kg-scale.json`、`r1-memory.json`
