# 09. 安全与功能回归报告

- **RBAC 与会话隔离单测**（[admin-access-perf.test.mjs](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/admin-access-perf.test.mjs)）：
  - 10 次连续导航在软有效期内仅 1 次 `/admin/me/permissions` 请求。
  - 并发刷新合并为 single-flight。
  - Token 切换立即失效旧会话快照并拉取新用户权限，限权角色无法访问未授权路由。
  - `clearAdminAccess()` 彻底阻断访问并清空 `sessionToken`。
- **Query Cache 隔离单测**（[admin-query-cache.test.mjs](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/admin-query-cache.test.mjs)）：
  - 参数排序规范化、single-flight、Token 切换不串用旧缓存、按标签失效通过。
- **后端通知聚合单测**（[test_admin_notification_summary.py](file:///d:/Users/Administrator/Desktop/南山小程序/tech-transfer-service/tests/test_admin_notification_summary.py)）：
  - 平台管理员查询不含 `GROUP BY` 与无关全表总数；组织管理员保留原有 `org_id` 数据范围过滤。
- **全量回归结果**：
  - 前端 `npm run lint` → 0 errors；`npm run build` → `2.33s`；`node --test tests/*.test.mjs` → `19 passed`（含 `admin-sidebar-badge`、`knowledge-graph-adapter`、`knowledge-graph-perf` 等）。
  - 后端 `ruff check` → PASS；`tools/architecture_audit.py --check` → `modules=28 edges=62 cycles=0`；`tools/export_openapi.py --check` → `PASS`；`pytest tests/test_admin_notification_summary.py tests/test_p8_graph_explorer_api.py tests/test_p8_knowledge_graph.py -q` → `14 passed in 3.36s`。
