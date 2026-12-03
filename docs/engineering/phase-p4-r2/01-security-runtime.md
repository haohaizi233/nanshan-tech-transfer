# Batch A：Admin Step-up 二次认证运行时闭环（01-security-runtime）

- 提交：`7b60578`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`（真实 PostgreSQL 事务/Redis 运行时在本地 Windows 无实例，见 `09-final-acceptance.md`）

## 修复内容

1. **统一策略注册表**：新增 `tech-transfer-service/core/step_up_policy.py`，集中定义高敏操作 Step-up 策略、`action` 与 `target` 归一化规则、请求摘要（`requestDigest`）及 `authorization_version` 校验逻辑。
2. **契约与校验修复**：更新 `tech-transfer-service/core/request_schemas.py`、`routes/me.py`、`modules/security/step_up.py`，补齐幂等 target 归一化、请求摘要绑定及版本绑定，防止重放或跨操作复用 Step-up 授权。
3. **前端统一二次认证**：在 `nanshan-frontend` 新增 `src/utils/adminStepUp.js` 与 `src/components/admin/AdminStepUpDialog.vue`，并在 `AdminLayout.vue` 挂载全局能力；已接入 `AdministratorManagement.vue`、`RolePermissionManagement.vue`、`PlatformConfiguration.vue`、`RecommendationStrategy.vue`。

## 测试证据

- `tests/test_phase_p4_r2_batch_a_step_up.py`、`tests/test_phase_p4_r_batch_a_security.py`、`tests/test_architecture_imports.py`、`tests/test_unified_auth_recovery.py`：69 passed（Batch A 提交后）；最终全量回归 `pytest tests -q` 全部通过（0 failed）。
- `nanshan-frontend`：`node --test src/utils/*.test.mjs tests/*.test.mjs` 65 passed，`vite build` 成功。
