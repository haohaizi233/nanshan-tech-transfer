# Batch C：推荐策略与行业词库发布隔离及兜底闭环（03-strategy-taxonomy-runtime）

- 提交：`538ce71`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`

## 修复内容

1. **已发布词库严格隔离**：更新 `tech-transfer-service/core/strategy_runtime.py`，确保线上检索与推荐运行时仅读取 `published` 状态词库，草稿/未发布词库不得泄露到线上结果。
2. **词库版本治理**：更新 `modules/recommendation_ops/ops_service.py` 与 `routes/recommendation_ops.py`，补齐词库版本历史、版本 Diff 对比及回滚能力，并接入 Step-up 与权限校验（`core/rbac_enforcer.py`）。
3. **Agent 策略与兜底执行**：更新 `nanshan-ai-agent/app/reranker.py` 与 `nanshan-ai-agent/app/main.py`，完整实现 4 种 `fallbackMode` 以及显式用户数量上限与 `defaultTopK` 的优先级控制。

## 测试证据

- `tech-transfer-service/tests/test_phase_p4_r2_batch_c_strategy_taxonomy.py`、`test_phase_p4_r_batch_b_strategy.py`、`test_phase_p4_r_batch_e_ops.py`：在全量回归中全部通过（0 failed）。
- `nanshan-ai-agent`：`pytest -q` 175 passed, 0 failed（含 `tests/test_phase_p4_r2_batch_c_fallback.py`）。
