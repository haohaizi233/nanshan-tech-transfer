# 05 — 导航状态机竞态与性能可观测性回归（P1-02）

## 1. 修复位置

- `nanshan-frontend/src/utils/adminNavigation.js`
- `nanshan-frontend/src/components/layout/AdminSidebar.vue`
- `nanshan-frontend/src/router/index.js`
- `nanshan-frontend/src/router/routeLoaders.js`
- `nanshan-frontend/src/utils/adminPerfMonitor.js`

## 2. 修复详情

1. **单一逻辑 Navigation ID 所有权**：
   - `AdminSidebar.vue` 点击触发 `beginNavigation(path, { source: 'sidebar' })`；`router.beforeEach` 调用 `adoptOrBeginNavigation(to.path)` 复用同一 pending 导航编号，避免同一次点击生成两个编号；嵌套或权限重定向通过 `updateNavigationTarget(navId, target)` 在原编号内更新目标。
2. **Vue Router 导航失败区分**：
   - `router.afterEach(to, _from, failure)` 检查 `isNavigationFailure(failure)`，区分 `duplicated`、`aborted`/`cancelled` 与真正异常，分别调用 `commitNavigation`、`cancelNavigation` 或 `failNavigation`；所有完成/取消/失败函数均校验 `navId >= adminNavigationState.value.navigationId`，确保旧导航不清空新导航的 pending 状态。
3. **菜单重复点击语义修复**：
   - `AdminSidebar.vue` 中仅当 `cur === target` 或处于 `/admin/ai/...`、`/admin/system/...` 模块子路由点击父级组菜单时跳过导航；从 `/admin/requirements/:id` 或 `/admin/cooperation/:id` 详情页点击所属列表菜单可正常返回列表首页。
4. **空闲预加载退让与可观测性清理**：
   - `routeLoaders.js` 在 `navigationStatus === 'pending'` 时暂停排空预加载队列，避免与当前导航争抢带宽/主线程；低核设备或 3G 网络并发上限降为 1，空闲回调超时延长至 2500ms/800ms。
   - `adminPerfMonitor.js` 在 commit/cancel/fail 时同步 `performance.clearMarks` 与 `performance.clearMeasures`，并将 `navMarks` 上限裁剪为 50 条。

## 3. 测试验证

- `nanshan-frontend/tests/navigation-state-machine.test.mjs`（2/2 通过）：验证 `adoptOrBeginNavigation` 复用 ID、嵌套重定向保持 ID 一致、旧导航取消/失败/迟到提交无法清空新导航状态。
- 实测性能改善（对比 P9 退化项）：常规环境 `ai_and_system_tabs` P50 由 P9 的 `141.09ms` 降至 **`67.35ms`**（优于基线 `98.72ms`）；弱终端冷加载由 P9 的 `2283.29ms` 降至 **`1070.87ms`**（优于基线 `1814.65ms`）。
