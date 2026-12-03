# Batch E：真实 LLM 用量计量与去重 Cohort 漏斗（05-llm-usage-and-cohort）

- 提交：`5cdb6b5`
- 验证级别：`CODE_VERIFIED` + `UNIT_VERIFIED`

## 修复内容

1. **Agent 侧 LLM 真实用量采集**：更新 `nanshan-ai-agent/app/runtime_trace.py`、`app/llm_client.py`、`app/schemas.py`、`app/main.py`，在每次模型调用返回结构化 `llmUsages` 明细（模型、Token 计量与耗时）。
2. **后端幂等落库**：新增 `tech-transfer-service/core/llm_usage.py`，并在 `modules/ai/chat_runner.py` 与 `routes/ai.py` 接入幂等落库，避免重试导致重复计费或重复统计。
3. **运营漏斗与用量统计**：更新 `modules/recommendation_ops/ops_service.py` 与 `routes/recommendation_ops.py`：
   - `get_ai_funnel` 基于 `recommendation_id` 做真实去重 cohort 转化漏斗聚合。
   - `get_ai_usage` 汇总真实持久化 LLM 运行事件，替代静态估算。

## 测试证据

- `nanshan-ai-agent`：`pytest -q` 175 passed, 0 failed（含 `tests/test_llm_usage_metering.py`）。
- `tech-transfer-service`：`tests/test_phase_p4_r2_batch_e_usage_cohort.py`、`tests/test_phase_p4_r_batch_e_ops.py` 全量回归通过（0 failed）。
