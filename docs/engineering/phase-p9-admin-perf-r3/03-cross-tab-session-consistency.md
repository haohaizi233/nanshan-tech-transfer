# 03. P0-B 跨 Tab 登录会话与 Token 刷新一致性（`4b605a9`）

## 根因
认证凭证分散存储在多个 `localStorage` key 中，跨 Tab 写入非原子；缺少跨 Tab 锁串行化与临时故障/明确失效的区分。

## 修复内容（[client.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/client.js)）
1. **单一原子化会话记录**：新增 `nanshan_admin_session_record`，封装 `version`、`userIdentity`、`loginSessionId`、`credentialRevision`、`accessToken`、`refreshToken`、`user`、`authzVersion` 与 `updatedAt`，并同步旧 key 保持兼容。
2. **跨 Tab 刷新串行化与同步**：使用 `navigator.locks.request('nanshan_admin_auth_refresh', ...)` 串行化刷新；锁内首先调用 `checkSiblingTabRotated()` 采纳同伴 Tab 已轮转的新凭证，避免重复刷新；引入 `BroadcastChannel('nanshan_admin_session')`（Node 环境调用 `.unref()` 避免测试进程挂起）与 `storage` 事件联动同步。
3. **临时故障保护**：`refreshAccessToken` 区分 `transient: true`（5xx / 429 / 408 / 网络异常）与明确刷新失效（401 / 400 / 403）；临时故障不调用 `clearSession()` 也不跳转登录页，清除会话前再次校对 `loginSessionId`。

## 真实多 Tab 浏览器验证
[admin-multitab-session-verify.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-multitab-session-verify.mjs) 使用同 BrowserContext 下的双页面验证（证据：[r3-multitab-session.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-multitab-session.json)）：
- `dualTab401AndNoRemount`：`refreshCallCount = 1`，双 Tab 均同步更新至 `tok-rot-2`，`shellMountsInitial = 1, shellMountsAfterRotate = 1`（PASS）。
- `logoutSyncAcrossTabs` / `sameUserReloginCrossTab` / `accountSwitchCrossTab` / `crossTabPermissionChange` 全部 PASS，`pageErrors = []`。
