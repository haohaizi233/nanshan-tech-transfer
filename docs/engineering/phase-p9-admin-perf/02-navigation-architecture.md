# 02. 导航体系与后台 Shell 架构

- **持久化 Shell**：[AdminLayout.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/layouts/AdminLayout.vue) 中的 `AdminSidebar`、`AdminHeader`、`AdminStepUpDialog` 在内部路由切换期间保持挂载，仅主内容区 `<RouterView>` 更新。
- **独立导航状态机**：新增 [adminNavigation.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/utils/adminNavigation.js)，维护 `pendingRoute`、`committedRoute`、`navigationId`、`navigationStatus`、`navigationError`，实现 latest-navigation-wins 竞态保护。
- **即时反馈与分段激活**：[AdminSidebar.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/components/layout/AdminSidebar.vue) 点击时立即标记 `.pending` 视觉反馈，`.active` 严格按路由分段匹配（`cur === target || cur.startsWith(target + '/')`），重复点击当前菜单不触发无效导航。
- **路由 Chunk 预加载**：新增 [routeLoaders.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/router/routeLoaders.js)，支持悬停 80ms、焦点触发与 `requestIdleCallback` 分批预加载高频业务路由（并发 ≤ 2，尊重 `saveData`/2G 网络，排除知识图谱/G6 与安全敏感页，登出即清理）。
