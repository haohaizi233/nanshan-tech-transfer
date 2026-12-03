# Batch F：前端细粒度路由权限与 Fail-Closed 门禁（06-frontend-permission-e2e）

- 提交：`c0a9cfa`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`（真实浏览器 Playwright E2E 为 `NOT_RUN`）

## 修复内容

1. **细粒度权限与 Fail-Closed 状态机**：更新 `nanshan-frontend/src/utils/adminPermissions.js`：
   - 明确区分权限加载状态 `loading` / `ready` / `failed` / `expired`。
   - 非 `ready` 状态与未授权子路由一律默认拒绝（default-deny / fail-closed），防止接口异常或过期会话误放行管理界面。
2. **路由守卫与侧边栏同步**：更新 `nanshan-frontend/src/router/index.js` 与 `src/components/layout/AdminSidebar.vue`，按子路由权限精准控制菜单可见性与页面访问。

## 测试证据

- `nanshan-frontend`：`node --test src/utils/*.test.mjs tests/*.test.mjs` 65 passed, 0 failed（含 `src/utils/adminPermissions.test.mjs`）。
- `nanshan-frontend`：`npm run build`（`vite build`）构建通过（129 modules transformed, built in 1.25s）。
- 浏览器端 Playwright E2E：本地沙箱未执行（`NOT_RUN`）。
