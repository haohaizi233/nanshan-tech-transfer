# 03. 权限快照缓存与安全边界

- **统一快照管理器**：重构 [adminAccess.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminAccess.js) 与 [adminPermissions.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminPermissions.js)：
  - 状态机扩充为 `UNINITIALIZED` / `LOADING` / `READY` / `STALE` / `FAILED` / `EXPIRED`。
  - 软有效期 `20s`（到期后后台静默刷新，不将界面重置为 `LOADING` 导致菜单闪烁），硬有效期 `120s`（超时必须阻塞重验）。
  - 后台刷新状态与快照状态分离（`isRefreshingPermissions` 独立），支持 single-flight 合并与内容浅比较跳过。
- **强制失效与会话隔离**：
  - Token 变化、跨标签页 `authorizationVersion` 变化、401/403 拒绝、`clearSession()` / 登出均立即失效并清理快照。
  - 过期响应（`requestRevision !== revision` 或 Token 已切换）一律丢弃，绝不污染新会话。
- **安全边界保持**：前端缓存仅用于加速导航与菜单渲染，后端所有 API 仍由 FastAPI RBAC 中间件与 `core/rbac_enforcer.py` 强制鉴权。
