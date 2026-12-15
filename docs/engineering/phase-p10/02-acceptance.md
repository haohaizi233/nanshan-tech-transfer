# Phase P10 验收证据与冻结矩阵

## 实测证据

2026-12-15 在隔离 PostgreSQL 和两个本地 OpenAI 兼容 Mock Provider 上运行。使用真实管理 API、登录和 Step-up 发布，实际启动 API、Agent、Chat Worker、Eval Worker 四个进程，Redis 通知关闭以验证 PostgreSQL 补偿同步。实测记录中的密钥标识是测试上游 Authorization 的截断哈希。

| 发布版本 | 收敛耗时 | 图谱实际调用 | 实际 Temperature | 测试密钥标识 |
| --- | ---: | --- | ---: | --- |
| 1 | 0.759 秒 | model-a | 0.2 | 56e4d70ef91a |
| 2 | 0.855 秒 | model-b | 0.8 | 89b7812bccc0 |
| 3，从版本 1 回滚 | 0.672 秒 | model-a | 0.2 | 56e4d70ef91a |

发布前后 PID 一致。API 为 10420，Agent 为 33360，Chat Worker 为 22848，Eval Worker 为 4276。版本 2 的图谱调用命中 model-b，同一版本的持久化聊天意图识别命中 model-a。评估任务跨越发布继续在版本 1 完成。版本 2 的上游流式中断使新评估任务进入失败终态，备用未续写。主模型 503 后备用成功接管，下一次调用跳过已熔断模型，冷却结束后首选模型通过恢复请求重新接管。撤销 model-a 的旧凭证后，绑定历史版本的请求使用备用，涉及已撤销凭证的回滚被拒绝。日志和密钥存储检查未发现测试密钥明文。

另外，两位管理员同时发布同一修订时，真实管理 API 分别返回 200 和 409，数据库只保留一个生产版本。主模型延迟、第一备用 503 时，运行时按顺序请求 A、B、C，第三次尝试在 0.689 秒返回结果，配置的业务预算为 1 秒。上游 401 将特定凭证标记失效，后续请求跳过该凭证。

既有后台图表和导航性能测试通过。图表 20 轮 SPA 切换的 P95 为 274 ms，离开后活动图表实例、缓存实例和观察器数量均为 0。

本地纯内存快照、场景候选读取和有效参数解析共执行 25,000 次。P50 为 0.002800 ms，P95 为 0.006100 ms。该测量不含 PostgreSQL 出站前撤销校验、并发租约、Agent 到 API 的网络开销或上游耗时。

## 命令与交付范围

| 命令 | 本地结果 |
| --- | --- |
| 在 Agent 目录运行 `python -m pytest -q --tb=short` | 200 通过、1 跳过，另有 67 个子测试通过 |
| 在后端目录运行 `python -m pytest -q -s tests/test_p10_runtime_unit.py tests/test_p10_runtime_processes.py tests/test_migrations_fresh_replay.py --tb=short` | 42 通过，其中新增 P10 用例 29 项、迁移回放 13 项 |
| 在前端目录运行 `npx playwright test ai-model-governance.spec.js` | 2 通过，真实 Chromium 交互，管理 API 使用可控测试响应 |
| 既有浏览器套件 `python tools/e2e_chat_chain.py --browser`，隔离 PostgreSQL、Redis、API 和 Mock Provider | 10 通过，包含后台导航、图表性能、H5 合作漏斗和推荐记录回归 |
| `npm run lint`、`npm run build` | 通过。模型管理按需加载，生产构建中该页 JS gzip 约 6.87 kB |
| 主服务 `python -m pytest -q --tb=short`，隔离 PostgreSQL、启用数据库集成用例（新增并发测试前） | 2968 通过、30 跳过、1 失败。本机缺少 pgvector 扩展，原有 HNSW 近邻检索用例失败 |
| `python tools/export_openapi.py --check` | 通过 |
| `ruff check . --no-fix`、`ruff format --check .` | 后端通过 |

真实浏览器截图见 [模型管理](screenshots/model-management.png) 和 [服务策略](screenshots/service-policy.png)。截图中的模型、用量状态和实例是测试夹具。管理 API、数据库持久化、真实 HTTP 上游调用与授权另由多进程集成用例验证。

新增迁移为 [061_ai_runtime_governance.sql](../../../tech-transfer-service/migrations/pg/061_ai_runtime_governance.sql)。后端改动集中在 [Runtime 模块](../../../tech-transfer-service/modules/ai_runtime)、[AI 业务接线](../../../tech-transfer-service/modules/ai)、[管理与内部 API](../../../tech-transfer-service/routes/ai_runtime.py)、[计量账本](../../../tech-transfer-service/core/llm_usage.py)、[Step-up](../../../tech-transfer-service/core/step_up_policy.py) 和 [RBAC](../../../tech-transfer-service/core/rbac_enforcer.py)。Agent 修改调用、图谱和生命周期入口，新增 [远程运行时客户端](../../../nanshan-ai-agent/app/runtime_gateway.py)。前端主要变更见 [模型与服务策略](../../../nanshan-frontend/src/views/admin/ai/AiModelGovernance.vue) 与 [运行监控](../../../nanshan-frontend/src/views/admin/ai/AiRuntimeMonitor.vue)。新增接口、权限、迁移命令和回滚步骤见 [架构与上线手册](01-architecture-and-runbook.md)。完整逐文件记录见本分支各逻辑提交。

P10 验收测试已加入 GitHub Actions 并输出 JUnit。当前提交留在本地，远端 CI 尚未执行，生产未启用此功能。

## 验收矩阵

| 编号 | 项目 | 状态 | 证据或缺口 |
| --- | --- | --- | --- |
| A01 | 模型注册 | PASS | 两个真实草稿模型通过管理 API 创建。浏览器完成新增 |
| A02 | 服务商管理 | PASS | 两个 Mock 网关由数据配置接入 |
| A03 | 参数配置 | PASS | 真实上游收到 0.2 → 0.8 → 0.2 |
| A04 | 密钥安全存储 | PASS | 认证加密、数据库密文、审计与日志探针 |
| A05 | 密钥热轮换 | PASS | 验证 model-b 新旧密钥标识不同且 PID 保持一致 |
| A06 | 业务模型分配 | PASS | 同个版本的持久对话意图走 model-a，图谱走 model-b |
| A07 | 统一调用链 | PASS | Agent HTTP 与评估 Worker 共用 Runtime |
| A08 | 配置热加载 | PASS | 四个进程的实际 PID 保持一致 |
| A09 | 多进程一致性 | PASS | 三次全部四个实例收敛，最长 0.759 秒 |
| A10 | 配置原子性 | PASS | 草稿隔离、旧任务继续旧版本、实际请求参数与版本对应。两位管理员并发发布仅产生一个版本 |
| A11 | 存量任务保护 | PASS | V1 任务跨 V2 完成，原有评分和终态生效 |
| A12 | 版本发布 | PASS | 草稿变更及无效验证均不改变生效版本 |
| A13 | 一键回滚 | PASS | 新版本 3 恢复历史模型。撤销凭证禁止回滚 |
| A14 | 多模型备用 | PASS | 首选和第一备用先后失败，第二备用实际接管 |
| A15 | 自动容灾 | PASS | 主模型 503 后备用接管 |
| A16 | 密钥异常处理 | PASS | 401 标记凭证失效，后续请求自动跳过 |
| A17 | 模型熔断 | PASS | 故障模型被跳过，健康事件可查询 |
| A18 | 自动恢复 | PASS | 冷却后的探测成功，首选模型恢复 |
| A19 | 总超时预算 | PASS | 1 秒预算内经历主模型超时、第一备用 503、第二备用接管，实测 0.689 秒 |
| A20 | 流式安全 | PASS | 上游中断后任务失败，未由备用拼接 |
| A21 | 业务降级 | NOT TESTED | 原有降级路径保留，全部候选失效的专用组合测试待补 |
| A22 | 能力验证 | PASS | 场景能力筛选、测试确认和无效发布拦截 |
| A23 | 运行监控 | PASS | 实际尝试、计量、失败与恢复事件驱动健康接口 |
| A24 | 生效反馈 | PASS | API 上报真实实例状态，浏览器显示部分实例已生效 |
| A25 | RBAC | PASS | 管理路由后端授权覆盖，未认证 API 请求拒绝，浏览器限制菜单和直达 URL |
| A26 | Step-up | PASS | 真实登录、密码二次认证、动作目标绑定，回滚和撤销均真实执行 |
| A27 | 完整审计 | PASS | 配置、测试、发布、回滚、撤销同事务审计。故障与恢复另有运行事件 |
| A28 | SSRF 防护 | NOT TESTED | URL、混合 DNS 和元数据有专项覆盖。真实 TLS 证书、重绑定竞态和重定向组合仍待验证 |
| A29 | 数据保护 | PASS | Schema 阻止受保护场景配置外部候选，业务证据清洗保留 |
| A30 | UI 体验 | NOT TESTED | 主流程和部分实例反馈已覆盖，密钥轮换、复杂排序及完整交互回归待补 |
| A31 | Embedding 兼容 | FAIL | 本地 PostgreSQL 缺少 pgvector，真实向量/HNSW 门禁未通过 |
| A32 | 全仓回归 | FAIL | 本地未满足 pgvector 环境门禁，远端 CI 尚未执行 |
