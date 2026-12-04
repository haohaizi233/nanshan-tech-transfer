# 转化业务 RBAC 权限矩阵（Batch A / A03）

| 角色 / 数据范围 | `GET /leads`, `GET /projects`, `GET /milestones` | `POST /leads`, `POST /projects`, `POST/PATCH/DELETE /milestones` | `GET /funnel` | `POST /matches/tasks` |
|---|---|---|---|---|
| 平台管理员 (`all`) | 允许全平台读取 | 允许合法跨机构（仍校验目标机构/负责人/资源一致性） | 全平台统计 | 允许 + 按自身作用域幂等 |
| 机构管理员 (`org`) | 仅本机构资源 | 仅本机构创建/修改；跨机构 `orgId`/`leadId`/`coopId`/`managerUserId` 返回 `403` | 仅本机构统计 | 仅可访问来源 + 本机构作用域幂等 |
| 技术经理人 (`self`) | 仅本人负责资源 | 仅本人负责且负责人限本人；越权返回 `403` | 仅本人统计 | 仅本人可访问来源 |
| 只读人员 (`business.read`) | 允许（受数据范围约束） | **403 拒绝** | 允许（受数据范围约束） | **403 拒绝** |
| 普通用户 / 已撤权账号 | **403 拒绝** | **403 拒绝** | **403 拒绝** | **403 拒绝** |
