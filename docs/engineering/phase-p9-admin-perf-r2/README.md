# Phase P9-R2：后台前端性能、并发一致性与稳定性收口验收报告

- **验收基线**：`8d3da024b28987fe8c7351f427b0e272e7d2aed3` (`main`)
- **修复提交序列**：
  - `431babd` — `fix(p9-r2-cache): eliminate stale query writeback, flight reuse, and observer leaks`
  - `86db330` — `fix(p9-r2-session): isolate loginSessionIdentity, full-lifecycle checks, cross-tab refresh, and RBAC hard-expiry`
  - `b97f2af` — `fix(p9-r2-router): bind explicit navigationId transactions across beforeEach, afterEach, and onError`
  - `943a5d5` — `perf(p9-r2-kg): coalesce graph resize/LOD RAFs and harden lifecycle teardown`
  - `4b7b59b` — `fix(p9-r2-kg): neutralize G6 minimap debounced callback on destroy`
  - 本次验收提交 — `test(p9-r2-acceptance): unify benchmark methodology, browser race tests, and P9-R2 acceptance report`

---

## A. 缺陷修复清单（P0 / P1）

| 优先级 | 问题域 | 根因定位 | 修复实现 | 关键文件 |
| --- | --- | --- | --- | --- |
| **P0** | 查询缓存失效后旧响应回写 UI / 复用旧 Promise / Observer 泄漏 | `adminQueryCache.js` 部分路径在 `cacheGeneration` / `tagGeneration` / `sessionGeneration` / `authorizationEpoch` 失效后仍返回原始 data；`invalidateQueryTags` 未隔离进行中请求；多消费者共用 flight 时单消费者取消缺少隔离；`clearQueryCache` 未重置活跃 `QueryObserver` | 新增并导出 `StaleQueryError` / `isStaleQueryError`；引入 `flightId` 与 `isFlightStillValid`；实现 `attachConsumerSignal`（仅当所有消费者取消时才中止共享请求）；将普通请求、缓存命中、合并请求及超出 `MAX_INFLIGHT` 降级路径全部纳入失效校验；`invalidateQueryTags` 同步隔离匹配 `inflightQueries`；`clearQueryCache({ resetObservers: true })` 同步重置活跃 Observer；`client.js` 的 `notifyError` 静默忽略 `StaleQueryError` / `STALE_QUERY` / `STALE_SESSION` | [adminQueryCache.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/adminQueryCache.js), [client.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/client.js), [admin-query-cache.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/admin-query-cache.test.mjs) |
| **P0** | 同用户重登会话未隔离 / 跨标签页刷新互踢 / RBAC 撤销与硬过期未清理 | `sessionIdentity` 仅基于 `userId` 计算，同用户退出重登后无法隔离旧请求/旧重试/403 响应；多标签页同时 refresh token 时后失败方可能清空新会话；RBAC 403/401 撤销与 `hardExpiresAt` 到期未强制递增 `authorizationEpoch` | 在 `client.js` 区分 `userIdentity` 与持久化 `loginSessionIdentity`（`LOGIN_SESSION_KEY`）及 `CRED_REV_KEY`；在发包前、重试前、refresh 前后、重放前、回包提交前全链路执行 `assertSessionActive()`；实现 `checkSiblingTabRotated()` 采纳其他标签页已轮转的新 token；在 `adminAccess.js` 对显式 403/401 撤销、`hardExpiresAt` 到期及 `invalidateAdminAccess({ revoke: true })` 触发 `authorizationEpoch` 递增与 `nanshan-admin-authz-changed` 事件 | [client.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/client.js), [adminAccess.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminAccess.js), [session-refresh-security.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/session-refresh-security.test.mjs), [admin-access-perf.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/admin-access-perf.test.mjs) |
| **P1** | 导航状态机 `beforeEach` / 重定向 / `afterEach` / `onError` 缺少事务绑定 | 连续快速导航或异步 chunk 失败时，旧路由回调可能提交或回滚新导航的状态 | 在 `adminNavigation.js` 对 `commitNavigation` / `cancelNavigation` / `failNavigation` 严格校验 `navId` 匹配并暴露 `window.__NANSHAN_NAV_STATE__`；在 `router/index.js` 通过 `routeNavIds = new WeakMap()` 与 `pendingRedirectNav` 跨重定向与异步钩子传递精确 `navId`；在 `AdminLayout.vue` 统计 `window.__NANSHAN_APP_SHELL_MOUNTS__` | [adminNavigation.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminNavigation.js), [index.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/router/index.js), [AdminLayout.vue](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/layouts/AdminLayout.vue), [navigation-state-machine.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/navigation-state-machine.test.mjs) |
| **P1** | 知识图谱 RAF 堆积、隐藏标签页无效绘制及销毁后 Minimap 定时器空指针 | `ResizeObserver` 与 `aftertransform` LOD 回调未合并 RAF；4x CPU 限速下退出图谱页面时，G6 `Minimap` 插件的 `@antv/util/debounce` 回调在 `graph.destroy()` 后延迟触发，访问 `this.context.model.getData()` 抛出 `Cannot read properties of undefined (reading 'getData')` | 在 `useGraphRenderer.js` 使用 `lodRafId` / `resizeRafId` 合并同帧请求并在 `document.hidden` 时跳过，配合 `adminPerfMonitor.js` 的 `pendingGraphRafs` 计数；在 `destroy()` 中先取消 RAF、调用 `graph.stopLayout?.()`、中和 `kg-minimap` 的 `onTransform.cancel?.()` 与 `renderMinimap` / `renderMask`、再 `graph.off?.()` 与 `graph.destroy()` | [useGraphRenderer.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js), [adminPerfMonitor.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminPerfMonitor.js) |

---

## B. 统一口径性能对比报告

所有基准测试均在 `nanshan-frontend` 生产构建（`dist/`，`vite preview`）上通过 Playwright + CDP 执行，拆分为 `visualFeedbackMs`（点击到反馈）、`routeCommitMs`（URL 提交）、`shellReadyMs`（页面壳就绪）、`dataReadyMs`（数据/图谱就绪）。

### 1. 三档网络与 CPU 基准对照

| 场景 / 指标 | `r2-normal` (0ms / 1x CPU, 30轮) | `r2-latency1000` (1000ms / 1x CPU, 30轮) | `r2-throttled` (300ms / 4x CPU, 10轮) |
| --- | --- | --- | --- |
| 冷启动耗时 `coldLoadMs` | 466.83 ms | 1596.67 ms | 1354.22 ms |
| `appShellMounts` / `activeGraphInstances` / `pendingGraphRafs` | 1 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 |
| `consoleErrors` / `pageErrors` / `unmatchedPaths` | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| **概览 ↔ 成果切换** (`visualFeedback` / `routeCommit` / `dataReady` P50) | 87.24 / 88.84 / 160.58 ms (P95: 233.3 ms) | 168.08 / 169.71 / 285.12 ms (P95: 358.42 ms) | 221.27 / 222.46 / 295.11 ms (P95: 664.62 ms) |
| **高频四列表切换** (`visualFeedback` / `routeCommit` / `dataReady` P50) | 73.22 / 73.85 / 149.74 ms (P95: 297.5 ms) | 89.46 / 90.12 / 168.44 ms (P95: 224.18 ms) | 100.63 / 103.27 / 175.74 ms (P95: 338.43 ms) |
| **AI / 系统 Tab 切换** (`visualFeedback` / `routeCommit` / `dataReady` P50) | 83.88 / 86.01 / 140.06 ms (P95: 216.28 ms) | 65.91 / 66.11 / 115.07 ms (P95: 185.14 ms) | 174.41 / 174.88 / 252.51 ms (P95: 568.53 ms) |
| **知识图谱进出** (`visualFeedback` / `routeCommit` / `dataReady` P50) | 169.3 / 190.44 / 565.33 ms (P95: 6403.3 ms) | 163.26 / 222.54 / 874.93 ms (P95: 9780.26 ms) | 224.64 / 349.58 / 1247.95 ms (P95: 30794.58 ms) |
| **侧边栏折叠** (`durationMs` / `layoutDurationMs` P50) | 366.84 / 19.61 ms | 330.12 / 18.3 ms | 365.06 / 68.01 ms |

证据文件：[r2-normal.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r2/evidence/r2-normal.json)、[r2-latency1000.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r2/evidence/r2-latency1000.json)、[r2-throttled.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r2/evidence/r2-throttled.json)。

### 2. 知识图谱规模压测（`r2-kg-scale`）

| 规模（节点 / 边） | `visualFeedbackMs` | `routeCommitMs` | `shellReadyMs` | `dataReadyMs` |
| --- | --- | --- | --- | --- |
| 80 / 200（开启动画 + `alphaDecay: 0.04`） | 72.86 ms | 179.12 ms | 229.68 ms | 21812.31 ms |
| 200 / 500（自动启用 `largeGraph` 优化） | 66.47 ms | 66.61 ms | 1409.55 ms | 1471.79 ms |
| 500 / 1500（自动启用 `largeGraph` 优化） | 96.36 ms | 97.08 ms | 3499.27 ms | 3719.62 ms |
| 1000 / 3000（自动启用 `largeGraph` 优化） | 75.52 ms | 76.20 ms | 7187.46 ms | 7626.76 ms |

证据文件：[r2-kg-scale.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r2/evidence/r2-kg-scale.json)。

### 3. 知识图谱 100 轮进入-交互-退出内存与实例稳定性（`r2-memory-kg`）

| 检查点（循环次数） | `naturalHeapMB` | `forcedGcHeapMB` | `domNodes` | `activeGraphInstances` | `pendingGraphRafs` |
| --- | --- | --- | --- | --- | --- |
| 0 | 11.94 MB | 10.88 MB | 1175 | 0 | 0 |
| 10 | 22.66 MB | 13.66 MB | 4195 | 0 | 0 |
| 30 | 44.35 MB | 16.44 MB | 10235 | 0 | 0 |
| 60 | 27.56 MB | 19.67 MB | 19295 | 0 | 0 |
| 100 | 38.67 MB | 24.76 MB | 31375 | 0 | 0 |

全过程 `appShellMounts = 1`、`consoleErrors = []`、`pageErrors = []`。证据文件：[r2-memory-kg.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r2/evidence/r2-memory-kg.json)。

---

## C. 自动化验证证据

1. **真实 Chromium Vue Router 竞态测试**（[admin-browser-race-verify.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-browser-race-verify.mjs)，证据：[r2-browser-races.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r2/evidence/r2-browser-races.json)）：
   - `appShellMounts`: `initial: 1, final: 1, remounts: 0`
   - `pageErrors`: `[]`
   - `asyncRaceAtoB`、`rapidABC`、`duplicateClick`、`permissionRedirect`、`backForward`、`chunkFailRecovery` 6/6 全部 `pass: true`。
2. **前端工程门禁**（`nanshan-frontend`）：
   - `npm run lint` (`eslint src`): 通过（0 errors）
   - `node --test src/utils/*.test.mjs tests/*.test.mjs`: **109 / 109 passed**（0 failed, 0 skipped）
   - `npm run build`: 通过（`vite build` 2.29s）
3. **后端工程门禁**（`tech-transfer-service`）：
   - `ruff check .`: All checks passed
   - `ruff format --check .`: 421 files already formatted
   - `mypy modules/security core/jwt_utils.py core/middleware.py --ignore-missing-imports --no-strict-optional --show-error-codes`: Success: no issues found in 26 source files
   - `python tools/export_openapi.py --check`: `OPENAPI_CHECK=PASS`
   - `python tools/ci_quality_gates.py`: `CI_QUALITY_GATES=PASS`
   - `python -m pytest tests/test_admin_notification_summary.py tests/test_static_asset_caching.py tests/test_p9_chart_statistics.py -q`: **11 passed in 1.65s**

---

## D. 最终风险与未执行项说明

1. **知识图谱循环切换的 DOM 节点增长**：在 `r2-memory-kg` 100 轮循环压测中，`activeGraphInstances` 与 `pendingGraphRafs` 始终归零，`forcedGcHeapMB` 仅从 10.88 MB 增至 24.76 MB（+13.88 MB / 100 轮），但 `domNodes` 以每轮约 +302 个节点线性增长（1175 → 31375），提示 G6 / Element Plus 在高频反复挂载-销毁循环中仍有离屏或浮层 DOM 节点驻留，建议后续针对长会话高频进出图谱的场景进一步排查 detached DOM。
2. **80 节点小图谱动画收敛耗时**：`r2-kg-scale` 中 80 节点开启了默认 `animation: true` 与 `alphaDecay: 0.04`，导致 `dataReadyMs` 为 21.8s，而 200~1000 节点触发 `largeGraph` 策略后仅需 1.47s~7.63s；可视体验与收敛速度之间可在后续按需微调 `alphaDecay`。
3. **30 分钟持续人工浸泡测试未执行**：本轮以自动化 100 轮 `r2-memory-kg` 检查点压测替代 30 分钟人工持续操作。
4. **本地可写 PostgreSQL 集成测试未执行**：当前环境 `.env` 指向远端只读数据库（`183.36.37.85:19258`），未配置可写的 `SMS_TEST_POSTGRES_DSN`，需在具备本地/CI 可写测试库的环境中执行完整 PG 集成测试套件。
5. **Vite 构建产物分包体积提示**：`npm run build` 仍提示 `charts-vendor`（547.39 kB）和 `kg-vendor`（1,414.03 kB）超过 500 kB，两者均已通过动态按需加载隔离，不影响首屏与常规列表页加载。
