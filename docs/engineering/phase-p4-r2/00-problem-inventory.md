# Phase P4-R2 问题定位清单与批次映射（00-problem-inventory）

- 基准分支：`main` (`7b0107fa9ceb7d7adf7dd768755639f665b3cef4`)
- 修复分支：`fix/phase-p4-r2-runtime-closure`
- 迁移基线：`tech-transfer-service/migrations/pg/047_phase_p4_r2_runtime_closure.sql`

## 问题定位与批次映射表

| Batch | 优先级 | 核心问题 | 修复模块 / 文件 | 提交 SHA |
|---|---|---|---|---|
| Batch A | P0 | Admin Step-up 请求体与后端契约不一致、策略分散、target 归一化缺失、`requestDigest`/`authorization_version` 绑定未闭环、前端缺少统一 Step-up 弹窗 | `core/step_up_policy.py`、`core/request_schemas.py`、`routes/me.py`、`modules/security/step_up.py`、`AdminStepUpDialog.vue`、`adminStepUp.js` | `7b60578` |
| Batch B | P0 | 资源级 RBAC 越权（组织管理员跨组织审核、普通模块权限越权、低 `data_scope` 修改高权限目标） | `core/resource_scope.py`、`core/rbac_enforcer.py`、`routes/admin.py`、`modules/admin/service.py`、`modules/system_management/rbac.py` | `097d7ef` |
| Batch C | P0/P1 | 未发布词库影响线上检索；词库缺少版本/Diff/回滚；`fallbackMode` 与 `defaultTopK` 未在 Agent 完整生效 | `core/strategy_runtime.py`、`modules/recommendation_ops/ops_service.py`、`routes/recommendation_ops.py`、`nanshan-ai-agent/app/reranker.py`、`nanshan-ai-agent/app/main.py` | `538ce71` |
| Batch D | P1 | `/ai/match` 未统一写入 `ai_chat_turn`、`match-` 点击旁路、缺少前端曝光上报、合作归因异常污染主事务 | `core/request_schemas.py`、`routes/ai.py`、`modules/cooperation/service.py`、`南山/src/utils/aiImpression.js`、`ai-match.vue` | `71b51ae` |
| Batch E | P1/P2 | AI 模型监控缺少真实 LLM Token/Cost 计量、漏斗未按 `recommendation_id` 去重归因 | `nanshan-ai-agent/app/runtime_trace.py`、`llm_client.py`、`schemas.py`、`core/llm_usage.py`、`modules/ai/chat_runner.py`、`ops_service.py` | `5cdb6b5` |
| Batch F | P1 | 管理后台子路由权限粒度不足、权限加载失败/过期未 Fail-closed | `nanshan-frontend/src/utils/adminPermissions.js`、`src/router/index.js`、`src/components/layout/AdminSidebar.vue` | `c0a9cfa` |
| Batch G | P1/P2 | `enableNewUserRegistration` 未拦截新用户注册、配置服务异常可能回落旧缓存、第三方集成仅凭环境变量报告健康 | `core/platform_config.py`、`modules/identity/service.py`、`modules/system_management/config_service.py` | `4a38b8f`, `d7a7242` |
