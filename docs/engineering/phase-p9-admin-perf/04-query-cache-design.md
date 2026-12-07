# 04. 页面状态与 Query Cache 治理

- **选择性 KeepAlive**：[AdminLayout.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/layouts/AdminLayout.vue) 使用 `<KeepAlive :include="KEEP_ALIVE_NAMES" :max="5">` 仅缓存 `AchievementView`、`RequirementView`、`InstitutionView`、`UserView`、`CooperationView`、`CapitalView` 6 个高频列表页，显式排除登录页、权限/安全页、知识图谱与监控页；在 `onDeactivated` 中自动关闭瞬时弹窗。
- **轻量查询缓存层**：新增 [adminQueryCache.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/adminQueryCache.js)（会话 + `authorizationVersion` 隔离、参数键序规范化、LRU 上限 80、single-flight、SWR、按标签失效，登出/权限拒绝自动清空）。
- **请求代次与竞态治理**：[useAdminListPage.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/useAdminListPage.js) 提供 `nextRequestSeq()` / `isLatestSeq()`；[client.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/client.js) 规范化 GET 去重参数顺序，正确区分 `AbortError` 与 `TimeoutError`，401 续期重放前校验会话与中止信号。
- **业务页按需加载**：`AchievementView` 与 `RequirementView` 将用户/机构表单选项延迟至打开新增/编辑弹窗时加载，并移除 `RequirementView` 的 50 条需求列表扫描。
- **轻量通知聚合**：前端轮询调整为 `20s`（不可见暂停、异常指数退避、载荷未变跳过更新）；后端 [dashboard.py](file:///d:/Users/Administrator/Desktop/南山小程序/tech-transfer-service/modules/admin/dashboard.py) 平台管理员角标改为单次 6 项 `pending` 计数查询，移除 5 项全表总数与 2 次 `GROUP BY`。
