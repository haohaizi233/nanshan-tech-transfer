# 04 — Query Cache 一致性、表单选项与通知轮询治理（P1-01, P1-03, P1-04）

## 1. Query Cache 响应式 SWR 与代次隔离 (`src/api/adminQueryCache.js`)

- **响应式订阅 (`createQueryObserver` / `useCachedQuery`)**：暴露 `data`、`loading`、`refreshing`、`error`、`updatedAt`、`isStale`、`refetch`、`invalidate`、`unsubscribe`。`OverviewView.vue` 的 `summary` 与 `trend` 已接入 `createQueryObserver`，后台 SWR 刷新完成时页面自动响应式更新；刷新失败保留未超过硬过期时间的可用旧数据并输出局部错误反馈。
- **硬过期 (`hardTtlMs`)**：超过 `hardExpiresAt` 的旧缓存直接驱逐，不允许继续作为可信数据返回。
- **代次防回填**：请求启动时捕获 `cacheGeneration`、`sessionGeneration`、`authorizationEpoch`、`sessionIdentity` 与各 tag 的 `tagGenerations`；响应返回时若期间发生 `clearQueryCache`、`invalidateQueryTags`、会话切换或权限变化，严禁回填缓存。
- **安全 Key 与内存边界**：缓存 Key 仅使用 `sessionIdentity`、`authorizationVersion`、`roleCode`、`dataScope`、排序 `organizationIds` 及规范化参数，绝不包含原始 Token；限制 `MAX_CACHE_ENTRIES = 80`、`MAX_ENTRY_BYTES = 512KB`、`MAX_TOTAL_BYTES = 8MB`、`MAX_INFLIGHT = 24`。

## 2. 真实写操作精确失效与事件通知 (`src/utils/adminEvents.js`)

- **业务页接入**：`AchievementView`、`RequirementView`、`RequirementDetailView`、`InstitutionView`、`MembershipReviewView`、`UserView`、`CooperationDetailView`、`CapitalView` 在新增、编辑、审核通过/驳回、上下架、认证审核等写操作成功后真实调用 `invalidateQueryTags(...)` 与 `dispatchAdminNotificationRefresh(...)`。
- **角色/管理员权限变更接入**：`RolePermissionManagement.vue` 与 `AdministratorManagement.vue` 在变更保存后主动调用 `clearQueryCache()`、`invalidateAdminAccess()` 与 `refreshAdminAccess({ force: true })`。

## 3. 表单按需选项状态机 (`src/composables/useFormOptionsLoader.js`)

- 将 `AchievementView.vue` 与 `RequirementView.vue` 中的 `formOptionsLoaded` 布尔标记升级为 `idle | loading | ready | stale | failed` 状态机，支持失败重试、并发共享请求、缓存失效联动与远程用户关键词筛选（突破原 50/200 条硬截断）。

## 4. 全局通知轮询生命周期 (`src/layouts/AdminLayout.vue`)

- 引入 `layoutDisposed`、`pollingGeneration`、`notificationAbortController`、`trailingNotificationRefresh` 与 `canPollNotifications()`。
- 组件卸载或会话清空/切换时立即中止在途通知请求、清除定时器并重置角标；在途期间收到 `nanshan-admin-notification-refresh` 事件时置位 `trailingNotificationRefresh`，待当前请求完成后自动补发一次刷新。

## 5. 单元测试结果

- `tests/admin-query-cache.test.mjs`：覆盖并发 single-flight、会话切换隔离、响应式 SWR 后台推送、硬过期失效、在途失效防回填、Key 无原始 Token。
- `tests/form-options-and-polling.test.mjs`：覆盖失败重试恢复、并发去重、Tag 失效自动标脏与会话清空重置。
