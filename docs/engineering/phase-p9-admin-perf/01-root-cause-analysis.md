# 01. 性能问题根因分析

通过生产构建 Playwright + CDP 基线测量与源码审计，定位出六大核心瓶颈：

1. **每次路由切换阻塞式请求权限接口**：`router.beforeEach` 每次均 `await refreshAdminAccess()`，且 `/admin/ai`、`/admin/system` 父路由重定向触发 **2 次** `/admin/me/permissions` 请求（基线 70 次导航共产生 71 次权限请求）。
2. **导航反馈滞后**：点击菜单后需等待路由守卫及 Chunk 加载完成才更新视觉状态。
3. **SmartTable 布局重算放大**：`ResizeObserver` 在侧栏 250ms 宽度动画期间逐帧触发整表扫描、`innerText` 与 `getComputedStyle`，导致单次侧栏折叠产生 P50=12 次、Max=15 次 Layout（耗时 P50=48.87ms，4x CPU 下 P95=210.82ms）。
4. **高频列表页无状态复用与挂载瀑布**：`AchievementView`、`RequirementView` 等每次返回均销毁重建，且挂载时立即并发请求分类、50 条活跃用户、机构列表；`RequirementView` 甚至额外拉取 50 条需求推断分类。
5. **知识图谱交互态误触全图重排**：`adaptedGraphData` 依赖选中节点/边及高亮集合，导致点击节点或高亮路径时重新执行 `setData` + `d3-force` 布局，且挂载时并发拉取「关系治理」与「产业情报」全量数据。
6. **通知轮询过密且后端复用全量统计**：前端每 5s 轮询，后端平台管理员角标复用 `dashboard_summary()`，额外执行 5 个全表总数统计与 2 次 `GROUP BY status` 查询。
