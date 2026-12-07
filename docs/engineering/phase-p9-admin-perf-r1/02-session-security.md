# 02 — 会话安全与权限边界（P0-03 & P0-01 Authz）

## 1. 修复位置

- `nanshan-frontend/src/api/client.js`
- `nanshan-frontend/src/stores/auth.js`
- `nanshan-frontend/src/utils/adminAccess.js`
- `nanshan-frontend/src/layouts/AdminLayout.vue`

## 2. 核心修复策略

1. **Session Generation & Stable Identity (`client.js`)**：
   - 新增模块级 `sessionGeneration` 与 `computeSessionIdentity(user, token)`（优先使用 `userId/userNo`，降级为不可逆短哈希，不在任何缓存 key 或日志中暴露原始 Token）。
   - `saveSession(token, user, refreshToken, { isTokenRotation })` 区分「同会话 Token 轮换」与「真实账号切换/登录」：同会话轮换不递增 `sessionGeneration`、不销毁 KeepAlive；账号切换或 `clearSession()` 立即递增 `sessionGeneration`、清空 `inflightGets` 与 `refreshFlight`，并派发 `nanshan-admin-session-changed` / `nanshan-admin-session-cleared`。
   - 监听跨标签页 `storage` 事件，同步检测多标签页登出、切换或 Token 轮换。
2. **Refresh Token 前后双重校验与会话隔离 single-flight (`client.js`)**：
   - `refreshFlight` 绑定 `{ sessionGeneration, sessionIdentity, refreshToken, promise }`，不同会话绝不共用刷新 Promise，旧会话 `finally` 仅清理自身引用。
   - 响应返回后、写入 `localStorage` 前再次核验 `sessionGeneration`、`sessionIdentity`、`refreshToken` 及当前登录态；任一不一致即丢弃响应且不重放请求。
   - `doRequest()` 在 401 处理中校验 `reqSessionGen === getSessionGeneration()`，旧会话 401 绝不触发 `clearSession()` 影响新会话。
3. **Pinia 同步 (`stores/auth.js`)**：
   - 监听 `nanshan-admin-token-rotated`、`nanshan-admin-session-changed`、`nanshan-admin-session-cleared`；`setUser()` 使用 `isTokenRotation: true` 与当前最新 `getToken()`，防止旧 `token.value` 覆盖新 Token。
4. **完整权限快照对比与 `authorizationEpoch` (`adminAccess.js` & `AdminLayout.vue`)**：
   - `isSnapshotEqual()` 完整比对 `userId`、`userNo`、`roleCode`、`dataScope`、排序后的 `organizationIds`、排序后的 `permissions`、`scopes` 与 `authorizationVersion`。
   - `computeAuthzScopeSignature()` 仅在实际授权范围变化或会话清空时递增 `authorizationEpoch`，驱动 `AdminLayout.vue` 中 `<KeepAlive :key="authorizationEpoch">` 重建缓存边界；正常后台续期且权限内容不变时 `authorizationEpoch` 保持不变。

## 3. 安全测试验证

- `nanshan-frontend/tests/session-refresh-security.test.mjs`（5/5 通过）：
  - 并发 401 仅触发 1 次刷新并安全重放，同会话轮换不递增 `sessionGeneration`。
  - 刷新期间注销，旧 Token 不复活、不重放。
  - 刷新期间切换账号，旧刷新响应被丢弃，新会话完整保留。
  - 刷新期间请求被 `AbortController` 取消，刷新成功后不重放。
  - 旧会话延迟返回的 401 不得清除新会话。
- `nanshan-frontend/tests/admin-access-perf.test.mjs`（通过）：
  - 10 次热导航 0 次权限 API 调用且 `authorizationEpoch` 稳定；`dataScope` / `organizationIds` / `roleCode` 缩小立即递增 `authorizationEpoch`；切换账号与退出登录完全隔离。
