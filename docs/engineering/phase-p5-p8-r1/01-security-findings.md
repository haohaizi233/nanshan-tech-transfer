# Batch A 安全审计发现与修复报告（A01–A05）

- **基准 Commit**：`3a4c25ae`
- **日期**：2026-12-04

## 1. 安全缺陷根因与修复

| 编号 | 缺陷 | 根因 | 修复 |
|---|---|---|---|
| A01 | `create_project()` 跨机构创建与关联越权 | 直接信任客户端 `orgId`、`managerUserId`、`leadId`、`cooperationIntentId`、`achievementId`、`demandId` | 新增 `modules/transfer_ops/authz.py`：`assert_org_writable`、`assert_manager_assignable`、`verify_linked_lead`、`verify_linked_cooperation`、`verify_linked_content` 与跨资源一致性校验，全部在 `FOR SHARE`/`FOR UPDATE` 事务内执行 |
| A02 | 里程碑及子资源 IDOR | `add_project_milestone` / `update_milestone_status` 仅检查 ID 是否存在，未校验父项目归属与权限 | 新增 `assert_project_access` 与 `assert_milestone_access`（JOIN `transfer_project` 校验父项目权限），并补齐 `get_project`、`update_project_status`、`assign_project_manager`、`list_project_milestones`、`delete_milestone` 全审计保护 |
| A03 | `ORGANIZATION_SCOPED` 误阻断平台管理员 | `ADMIN_ROUTE_PERMISSIONS` 将 P7 接口固定为 `ORGANIZATION_SCOPED`（仅允许 `data_scope='org'`） | 不改动 `ORGANIZATION_SCOPED` 原有语义；将 P7 `/admin/transfer-ops/*` 全部登记为 `DataPolicy.SCOPE_AWARE`，由业务授权服务按 `all`/`org`/`self` 执行精确资源隔离 |
| A04 | 双向匹配任务全局幂等键泄露 | `bidirectional_match_task.idempotency_key` 全局唯一且未校验来源访问权与请求体摘要 | 迁移 `054_phase_p5_p8_r1_transfer_security.sql` 增加 `idempotency_scope`、`actor_user_id`、`org_id`、`request_digest` 与 `(idempotency_scope, idempotency_key)` 唯一约束；校验来源可访问性，同作用域摘要不一致返回 `409` |
| A05 | 缺少实库安全回归门禁 | 仅存在单测，缺少真实 PG/JWT/路由端到端安全测试 | 新增 `tests/test_p5_p8_r1_transfer_security_pg.py`，并接入 CI 强制步骤 `Security Resource Scope Gate (P5-P8-R1 Batch A)`（0 skip / 0 failure） |
