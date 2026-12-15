# Phase P10 架构与上线手册

## 配置和执行

主服务负责配置、权限、审计和凭证。Agent 通过私网 HTTP 调用主服务的生成接口，继续在自己的进程执行原有意图解析、推荐、图谱证据校验和降级。评估执行器在现有调用点直接使用同一个 Runtime，保留评估报告解析、评分和 SSE 终态。后台通过两个独立路由管理模型和业务分配。

迁移 061 新增运行时配置、不可变版本、凭证、实例、熔断、并发租约和健康事件。注册对象和有序路由保存在同一个强类型、哈希校验的版本内。发布行受 PostgreSQL 触发器保护。草稿修订和生产版本由单行锁及比较检查保护。凭证独立存储并通过 UUID 和接入地址指纹引用。评估任务和持久聊天任务保存模型配置版本，聊天任务沿用原推荐策略、词库、执行 ID 和租约。发布事务提交后发送 Redis 通知，所有服务有 PostgreSQL 版本补偿，Agent 则从主服务同步版本。

| 场景 | 能力要求 | 数据边界 | 降级 |
| --- | --- | --- | --- |
| 意图识别 | 文本与 JSON | 内部或部署批准的外部服务 | 原有启发式分类或可重试失败 |
| 推荐重排序 | 文本与 JSON | 内部或部署批准的外部服务 | 原有确定性排序 |
| 成果评估 | 文本、JSON 与流式 | 企业内部 | 明确任务失败，保留历史报告 |
| 知识图谱分析 | 文本与 JSON | 企业内部 | 仅显示授权证据中的确定性摘要 |

Embedding 保持已有 Hash 64 维、版本、pgvector 和 HNSW 链路。生成式路由拒绝 Embedding 模型。通用聊天沿用 Agent 的意图和推荐编排。

## API、权限与凭证

管理端前缀为 `/api/tech-transfer/v1/admin/ai/runtime`。读写草稿分别使用 `GET /config`、`PUT /draft`。另有 `POST /draft/validate`、`POST /draft/publish`、`GET /versions` 和 `POST /versions/{version_id}/rollback`。模型检测和发现分别通过 `POST /models/test`、`POST /providers/{provider_id}/discover-models`。凭证元数据和创建使用 `GET /credentials`、`POST /credentials`，紧急撤销用 `POST /credentials/{credential_id}/revoke`。监控使用 `GET /instances`、`GET /health`、`GET /events`、`GET /usage`。接口定义见 [OpenAPI](../../api/openapi.json)。

管理端权限新增 `ai.model.read`、`ai.model.manage`、`ai.model.test`、`ai.credential.manage`、`ai.runtime.publish`、`ai.runtime.rollback`、`ai.routing.manage`、`ai.health.read` 和 `ai.usage.read`。发布、回滚、创建或撤销密钥使用项目现有的一次性 Step-up。业务路由编辑需要路由和草稿权限，生产变更在发布时绑定修订、现行版本和内容摘要。凭证预确认只发送密钥摘要。实际凭证写入在加密后进行，明文仅存在于授权执行者内存。管理 API 仅返回引用和状态。

独立私网前缀 `/internal/ai/runtime` 提供 `GET /version`、`POST /instances` 和 `POST /complete`。使用专属 `X-AI-Runtime-Token`。Agent 的权限限定为已绑定场景的生成、版本查询和 Agent 实例上报。评估仍在后端执行器内运行。已有 Agent 只读数据库角色无需取得凭证或配置表权限。Caddy 公网入口沿用 `/internal/*` 拒绝规则。

## 路由、故障与安全

每次上游尝试具有独立幂等 ID。逻辑调用 ID、场景、模型与凭证版本、配置版本、尝试序号、延时、首段延时、错误分类和实报用量写入已有 `ai_llm_usage_event`。缺失实报时保留空值。上游错误正文不进入审计、SSE 和日志。旧 Agent 路径仍使用既有持久化 Outbox。托管调用由主服务直接写同一台账，写入失败与业务执行隔离，进程崩溃导致的计量缺口仍需补偿机制。

路由有首选与最多三个备用。上游认证失败隔离对应凭证，限流或配额信号触发同接入地址的冷却。熔断以 PostgreSQL 事务协调，支持连续失败、滑动窗口、冷却、指数退避和单个半开探测。流式内容发出后失败会结束本次生成。切换候选共享业务墙钟预算。参数 Field 类型、场景 Token 上限、请求上限和任务预算共同限制资源。路由选项仅用于部署授权业务。

配置推送以 PostgreSQL 为权威。Redis 信号只有版本、哈希和事件标识。默认允许缓存最近确认版本 30 秒。有界缓存最多保留 16 个历史版本。每次连接在解析、校验和固定目标 IP 后，出站前检查凭证撤销状态。控制面短时不可达但本地有快照时保留快照。无法验证撤销状态的调用会停止。撤销提交前已经通过授权或发到上游的请求可能完成，系统不承诺从第三方撤回内容。

服务地址必须由部署配置批准。外部仅 HTTPS，TLS 使用原始域名验证，连接使用已检查的 IP。内部只允许指定来源和允许网段的交集，生产拒绝 Loopback。禁止访问元数据地址、危险协议、携带凭证或查询字符串的地址，以及出站重定向。内部 HTTP 仅用于受控内网的兼容服务，权限范围由部署时批准的独立模型网关定义。

## 部署、迁移和回滚

1. 在预发布应用 061 并重放验证。执行仓库现有的 `tech-transfer-service/tools/apply_pg_migrations.py`。运行角色沿用 `application_role`，Agent 沿用 `ai_reader_role`。
2. 单独向 API 和评估执行器注入 `AI_RUNTIME_ENCRYPTION_KEYS` 与 `AI_RUNTIME_ENCRYPTION_ACTIVE_KEY`。JSON keyring 的值使用由 `cryptography.fernet.Fernet.generate_key()` 产生的值。更换根密钥时保留可解密历史凭证的旧密钥。Agent 不需要此 keyring。
3. API 和 Agent 使用至少 32 个随机字符的 `AI_RUNTIME_AGENT_TOKEN`。在私网设置 `TECH_TRANSFER_API_URL`，Compose 使用 `http://api:8787`。系统服务可以使用同机地址或经保护的服务地址。通过 `AI_RUNTIME_INTERNAL_ORIGINS` 指定精确的 `scheme://host:port` 到 CIDR 数组的映射。外部使用 `AI_RUNTIME_EXTERNAL_ORIGINS` 的 HTTPS origin 数组。两个变量均为 JSON。配置沿用现有 TLS 信任链。
4. 在只使用现有环境变量的部署中，可运行 `python tools/import_ai_runtime_env.py` 暂存候选服务和密钥。导入幂等、仅允许空草稿，保留主备及评估映射建议。测试并启用模型、保存分配后由授权管理员首次发布。导入不会自动启用或发布。已有配置模式切换前先排空未绑定版本的旧任务。
5. 启用 `AI_RUNTIME_ENABLED` 的初始切换涉及部署进程配置。此后模型、参数、路由和 API Key 变更通过版本发布热加载。新任务读取新版本，旧任务维持已有版本。先在低风险环境确认四类实例已实际应用相同版本，再引入真实流量。
6. 常规换钥时登记新版本，通过模型测试后在草稿指向新密钥并发布。旧密钥在确认所有引用版本停用或过期后执行撤销。紧急撤销立即检查所有版本，回滚不会恢复已撤销或失效的凭证。
7. 使用历史版本回滚时，系统重新验证安全边界和凭证，生成新的单调递增版本。应急关闭功能开关属于部署级切换，只有经审批、确保旧上游凭证仍安全有效并排空托管任务时才可使用。保留数据库版本和审计，避免反向删除 061 的数据。

## 已知限制

当前界面按草稿统一编辑，支持主访问密钥选择和发布轮换。多个备用密钥可通过 API 配置。现有健康与用量视图覆盖请求、延迟、用量、版本和切换事件。独立的账单成本、定时探测、企业 KMS 接入、根密钥批量重加密、每个厂商的工具和视觉能力实测仍未实施。本阶段只验证标准文本、结构化 JSON、SSE 和少量适配器特定生成参数。生产保留策略及 API 横向扩容容量需要在预发布压测后确定。
