# 07. P1-B 导航事务隔离与 Chunk 错误副作用控制（`1f56ef4`）

## 修复内容
1. [adminNavigation.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminNavigation.js)：为 `beginNavigation` 引入 `adopted` 标记；`adoptOrBeginNavigation` 仅认领一次尚未被 `router` 认领的侧边栏交互事务（`!cur.adopted && cur.source !== 'router'`），并发同路径或不同 query 导航必获独立 `navigationId`。
2. [router/index.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/router/index.js)：`router.onError` 严格校验 `const isCurrent = navId != null && failNavigation(...)`，过期/被取代导航的 Chunk 加载失败立即返回，严禁调用 `window.location.assign()` 或弹出错误 Toast。

## 验证证据
- 单元测试：[navigation-state-machine.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/navigation-state-machine.test.mjs)（`P9-R3 P1-B` 用例通过）。
- 真实 Chromium 竞态验证：[r3-browser-races.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-browser-races.json)，覆盖 `asyncRaceAtoB`、`rapidABC`、`duplicateClick`、`permissionRedirect`、`backForward`、`chunkFailRecovery`（`fullPageReloads: 0`）与 `samePathQueryAndNextNav`（`navIdBeforeQuery: 11 -> navIdAfter: 12`），7/7 全部 PASS，`appShellMounts.remounts = 0`、`pageErrors = []`。
