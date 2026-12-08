# 07. P0-D 会话原子性与凭证版本最终收口（`79849a4`）

## 修复内容（[client.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/client.js)）
1. **唯一权威会话记录与注销墓碑**：新增 `LOGOUT_TOMBSTONE_KEY = 'nanshan_admin_session_logged_out'`，退出后即使遗留旧版分散 key 也不会重建会话；`nanshan_admin_session_record` 作为唯一权威源。
2. **热路径内存记忆化**：引入 `cachedSessionRaw` / `cachedSessionRecord`，仅当 `localStorage.getItem(SESSION_RECORD_KEY)` 字符串变化时才重新 `JSON.parse`，消除高频 `getToken()` / `getSessionIdentity()` 重复解析开销。
3. **凭证版本条件清除**：导出 `clearSessionIfCurrent(expectedLoginSessionId, expectedCredentialRevision)`，在 `navigator.locks.request('nanshan_admin_auth_refresh', ...)` 锁内同时核对 `loginSessionId` 与 `credentialRevision`；`doRequest()` 401 失败分支仅在 `clearResult.cleared === true` 时才跳 `/login`。

## 验证证据
- 单元测试：[session-refresh-security.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/session-refresh-security.test.mjs)（`P9-R4 P0-D` 用例通过）。
- 3-Tab 真实浏览器竞态：[r4-multitab-session.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-multitab-session.json)，6/6 场景 PASS（`dualTab401AndNoRemount`、`logoutSyncAcrossTabs`、`sameUserReloginCrossTab`、`accountSwitchCrossTab`、`crossTabPermissionChange`、`threeTabDelayedRefreshBarrier`）。
