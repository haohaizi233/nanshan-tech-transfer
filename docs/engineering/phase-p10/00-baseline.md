# Phase P10 架构基线与实施计划

基线提交为 `7a0361584ea0038afd7e4941387f54214a1ea847`。已 fetch GitHub 并执行 fast-forward 检查，本地与远端主分支一致。保留原有未跟踪的 `nanshan-frontend/test-results/`。仓库未发现 AGENTS.md。增量迁移目前到 060。

| 调用路径 | 现状与边界 | 接入目标 |
| --- | --- | --- |
| Agent `router.py` | 意图分类使用 `LLM_*`，同步 JSON，保留规则降级、输出条件校验和请求预算 | `intent_routing` |
| Agent `reranker.py` | 同步 JSON，保留候选 ID、推荐策略和确定性排序，使用 Agent 的调用日志及 Usage Outbox | `recommendation_rerank` |
| Agent `services/graph_rag.py` | 同步 JSON，保留已授权证据、结果清洗和确定性图谱说明 | `graph_analysis` |
| API/Chat Worker → Agent | 同步聊天和后台 SSE 共用 Agent 编排，异步执行保留围栏、重入和推荐策略版本 | 按执行绑定版本，沿用意图和重排序场景 |
| API/Eval Worker → `modules/ai/provider.py` | Hermes 或兼容网关，`AI_PROVIDER_*`，流式报告、应用 Schema、隐私过滤和现有评分逻辑 | `achievement_evaluation` |
| Embedding Worker/混合检索 | Hash 向量、64 维、pgvector/HNSW、内容哈希与队列独立演进 | 保留原向量空间与索引；Embedding 不参与生成式路由 |

Agent 现有生成调用有有限重试及单个环境变量备用模型。评估调用设置连接读取超时，支持逐段进度。当前 Compose 和 systemd 分别部署 API、Agent、Chat Worker 和 Eval Worker，CI 使用 PostgreSQL 及 Playwright。管理端沿用 `AiConfigView` 的模块导航和既有权限路径。

## 实施顺序

1. 架构与测试基线。
2. PostgreSQL 版本、凭证、并发控制、健康及实例状态。
3. 兼容协议、地址约束、可撤销凭证、预算与模型选择。
4. 版本监视、Agent 和评估接线、任务绑定及管理 API。
5. 管理交互、计量、故障注入、回归和发布证据。

API 作为模型调用和配置控制面。Agent 使用单独授权的私网生成协议，接收版本及输出，数据库最小权限不变。评估 Worker 在原有入口使用同一套后端 Runtime。已发布快照保留密钥引用，发起每次上游调用前读取凭证状态。PostgreSQL 是权威来源，Redis 版本信号仅加速收敛。

## 改造前测试

Agent 在其目录运行 `python -m pytest -q --tb=short`，200 项通过，1 项跳过，67 个子测试通过。主服务同命令共 2971 项，2761 项通过、209 项跳过、1 项失败。失败用例为通知摘要，其未使用本地隔离 DSN，连接现有配置指向的远端数据库时被关闭。基线运行未设置集成测试 DSN。

## 初始验收矩阵

| 范围 | 初始状态 |
| --- | --- |
| A01–A32 | NOT TESTED |
