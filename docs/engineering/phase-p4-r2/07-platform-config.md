# Batch G：平台配置生效、多 Worker Fail-Closed 与集成状态治理（07-platform-config）

- 提交：`4a38b8f`、`d7a7242`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`

## 修复内容

1. **注册开关真正拦截**：更新 `tech-transfer-service/modules/identity/service.py`（`find_or_create_user`）与 `routes/auth.py`（`register_challenge`），读取 `get_effective_platform_config(fail_closed_on_error=True)`，当 `enableNewUserRegistration=False` 时拒绝新用户注册并保留既有用户登录能力。
2. **多 Worker Fail-Closed 语义**：将 `get_effective_platform_config` 下沉至 `tech-transfer-service/core/platform_config.py`（`config_service.py` 保留兼容包装并传 `cursor_factory=get_cursor`，彻底消除 `('identity', 'system_management')` 循环依赖）。当 `fail_closed_on_error=True` 且 DB 异常时直接返回 HTTP `503`（`TT_COMMON_50301`），绝不回退到可能过期的进程内缓存。
3. **第三方集成 4 维真实状态**：更新 `modules/system_management/config_service.py`，禁止仅凭环境变量存在就返回健康状态，统一输出 4 维检测状态与脱敏摘要。

## 测试证据

- `tests/test_phase_p4_r2_batch_g_config_integrations.py`、`tests/test_phase_p4_r_batch_c_config.py`、`tests/test_architecture_imports.py`、`tests/test_cov_ach_identity.py`、`tests/test_sms_gateway_service.py`：在最终全量回归中全部通过（0 failed）。
