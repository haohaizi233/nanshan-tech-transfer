# 03 — KeepAlive 页面生命周期与请求代次治理（P0-01 & P0-02）

## 1. 修复位置

- 新增核心模块：`nanshan-frontend/src/composables/useAdminPageLifecycle.js`
- 增强模块：`nanshan-frontend/src/api/useAbortable.js`、`nanshan-frontend/src/composables/useAdminListPage.js`
- 接入业务页面：
  - 6 个 KeepAlive 页面：`AchievementView.vue`、`RequirementView.vue`、`InstitutionView.vue`、`UserView.vue`、`CooperationView.vue`、`CapitalView.vue`
  - 5 个高频业务/运营页面：`OverviewView.vue`、`ai/RecommendationRecords.vue`、`ai/AiRuntimeMonitor.vue`、`system/SystemOverview.vue`、`KnowledgeGraphView.vue`

## 2. 治理机制

1. **统一页面生命周期 (`useAdminPageLifecycle.js`)**：
   - 统一维护 `isActive`、`isDisposed`、`lastLoadedAt`、`activationGeneration`、`requestGeneration`、`needsRevalidate`、`cacheInvalidated`。
   - **首次加载去重**：`onMounted` 执行 `onLoad`；紧随其后的首次 `onActivated` 自动跳过重复请求。
   - **重激活策略**：未过期且未收到精确失效事件时立即恢复列表、页码、筛选条件与滚动位置；过期或收到 `nanshan-admin-cache-invalidated` 事件后执行非阻塞后台刷新。
   - **停用清理**：保存滚动位置、递增 `activationGeneration`、中止页面专属读请求（`listChannel` / `detailChannel` / `editChannel` / `optionsChannel`）、关闭编辑/审核/详情弹窗并清理敏感或临时状态；权限或会话变化触发 `securityReset` 时立即清空残留列表数据。
2. **多通道可取消请求与状态提交守卫 (`useAbortable.js` & `useAdminListPage.js`)**：
   - `createChannel(name)` 隔离列表、详情、编辑、表单选项通道，避免互不相关的请求互相取消。
   - `runDetailed()` 返回 `{ status: 'ok' | 'aborted' | 'stale' | 'timeout' | 'error', data, error, seq }`，彻底区分业务空数据 `null` 与取消/过期。
   - 所有状态写回与 `finally` 中的 `loading = false` 均受 `lifecycle.isCurrentRequest(guard)`（校验 `seq`、`activationGen`、`sessionGen`、`authzEpoch` 与 `isDisposed`）保护，旧请求的 `finally` 或迟到错误绝不覆盖新请求状态。

## 3. 测试覆盖

- `nanshan-frontend/tests/page-lifecycle-and-race.test.mjs`（3/3 通过）：
  - 确定性 120ms vs 15ms 并发竞态：后发先至结果胜出，迟到失败请求不覆盖成功数据与错误信息，且不提前清除新请求 `loading`。
  - 10 次连续快速搜索、分页切换、请求中途停用、请求中途卸载、请求中途注销、旧会话请求晚于新会话返回，全部拒绝脏写回。
  - KeepAlive 首次挂载仅加载 1 次、有效期内重激活 0 请求、失效事件后激活自动刷新、连续 100 次激活/停用循环状态严格有界。
