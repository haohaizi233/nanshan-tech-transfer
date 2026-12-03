# Batch B：资源级 RBAC 与数据范围校验（02-rbac-resource-scope）

- 提交：`097d7ef`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`

## 修复内容

1. **资源范围判定器**：新增 `tech-transfer-service/core/resource_scope.py`，统一解析管理员角色、`data_scope` 等级与所属组织范围。
2. **强制执行层收口**：更新 `core/rbac_enforcer.py`、`routes/admin.py`、`modules/admin/service.py`、`modules/system_management/rbac.py`：
   - 审核队列与审核端点强制按组织范围过滤，阻断组织管理员越权查看或操作非本组织资源。
   - 平台级模块路由增加显式平台权限门禁。
   - 管理员/角色变更校验目标对象 `data_scope` 等级，禁止低权限管理员修改高权限目标。

## 测试证据

- `tests/test_phase_p4_r2_batch_b_rbac_scope.py`：在 Batch B 专项回归（54 passed）及最终全量回归（`pytest tests -q`，0 failed）中均通过。
