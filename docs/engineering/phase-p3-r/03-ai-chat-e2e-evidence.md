# Phase P3-R · R4 AI 对话真实 E2E 验收证据

## 1. 本轮执行（2026-12-01，R9 改动后回归）

- **命令**：`cd tech-transfer-service && E2E_DB_USER=postgres E2E_DB_PASSWORD=postgres123 python tools/e2e_chat_chain.py`
- **证据文件**：`docs/engineering/phase-p3-r/evidence/r4-e2e-r4-e2e-20261201t004504z.json`
- **合并远端 main 后复跑**：`evidence/r4-e2e-r4-e2e-20261201t005440z.json`（在 `d2900b5` 基线上再次 12/12 PASS，证明与最新 main 兼容）。
- **结果**：`{"total": 12, "passed": 12, "failed": 0}`，退出码 0。

### 真实运行链组成（非 Mock 调用链）
1. 专用数据库 `tech_transfer_e2e`（仅测试库，绝不触碰业务库）+ `migrations/pg` 全量迁移（001..043）；
2. 确定性 Fake LLM（OpenAI 兼容 `/chat/completions`，支持故障注入 `/control`）——**受控替身，仅替代付费模型，不替代 PG/Worker/协议**；
3. `nanshan-ai-agent` 独立 uvicorn 子进程（:18001）；
4. `tech-transfer-service` 独立 uvicorn 子进程（:18787）；
5. `run_ai_chat_worker.py` 独立 Chat Worker 子进程。

链路：`POST /ai/chat(respond-async)` → `ai_chat_turn(queued)` → Chat Worker claim → Execution Slot/Lease → `Agent /internal/ai/chat/stream`（NDJSON）→ `finish_run(CAS)` → `GET /ai/chat/turns/{turnId}` 终态。

### 12 场景结果（全部 PASS）

| 场景 | 验收点 | 实际结果 |
|---|---|---|
| S1 分层健康 | service/agent /health=200；`/internal/ai/ready`=200 schemaVersion=1；worker_alive/agent_alive=True | PASS |
| S2 异步问答 | submit=200 → polls=2 → `succeeded` stageSeq=4 replyLen=208 | PASS |
| S3 异步检索 | submit=200 → polls=2 → `succeeded` stageSeq=6 **cards=1** replyLen=81（真实 DB 卡片，非臆造） | PASS |
| S4 历史恢复 | `GET /ai/chat/messages`=200，messages=4，roles=[user,assistant,user,assistant] | PASS |
| S5a LLM 故障降级 | 明确终态 `succeeded`，cards=1（规则兜底，真实卡片） | PASS |
| S5b LLM 故障无兜底 | `failed` + `errorCode=TT_AI_50201` + 「AI 服务暂时不可用，请稍后重试。」 | PASS |
| S5c LLM 挂起（CHAT-08） | 有界 **55.7s** 进入 `failed` + `TT_AI_50401`（不再无限生成） | PASS |
| S7a 重复提交（CHAT-09） | 同 turnId 双提交均 202，历史仅 1 条（不重复执行） | PASS |
| S7b turnId 冲突（CHAT-10） | 同 turnId 异内容 → **409** `TT_COMMON_40902` | PASS |
| S7c 密钥错误（CHAT-03） | 错误/无密钥 → 401，正确密钥 → 200 | PASS |
| S7d Worker 崩溃（CHAT-05/06） | Worker 执行中终止 → 租约回收 → `succeeded` stageSeq=6（无重复提交） | PASS |
| S6 Agent 下线 | `failed` + `TT_AI_50301` 结构化错误 | PASS |

### 与任务书 CHAT-01~30 的对应
本 E2E 覆盖 CHAT-03/05/06/08/09/10（故障注入）；CHAT-04（202 处理）、CHAT-11/12（提交/轮询响应丢失）、CHAT-16/17/23/24/25（前端 generation/清空/多 worker/多轮）由前端测试 `tests/ai-chat-*.test.mjs` 覆盖；CHAT-29/30（H5/小程序生产构建实际交互）与 CHAT-01/02/07/13/14/15/18/19/20/21/22/26/27/28 中需真实生产/浏览器环境的部分见 §3 与 `07-deployment-verification.md`。

## 2. 前序 E2E 基线（2026-11-30）

`r4-e2e-r4-e2e-20261130t103913z.json`：12/12 PASS（同样场景集）。本轮 12/12 与之对齐，证明 R9/R10/R11 改动未破坏 AI 对话主链路。

## 3. 未执行 / 受限项（不伪造 PASS）

| 项 | 状态 | 原因 |
|---|---|---|
| CHAT-29 H5 生产构建实际交互 | BLOCKED | 本会话无 H5 浏览器实际操作环境；前端单测与构建脚本已通过 |
| CHAT-30 微信小程序生产构建实际交互 | BLOCKED | 需微信开发者工具/真机；构建脚本与单测已通过 |
| 付费真实模型联调（L8） | NOT RUN | 预算/授权约束；Fake LLM 为受控替身，不冒充真实模型效果 |
| 生产环境 AI 对话 Smoke Test（L9） | BLOCKED | 无生产机访问权限，清单见 `07-deployment-verification.md` |
| 多轮业务验收（4 轮上下文继承，R4.2） | PARTIAL | S2/S3/S4 验证同会话多轮收发与历史恢复；复杂条件继承的 4 轮业务断言需真实语料与业务验收 |

## 4. 关键结论

**修复前**（R0 取证）：检索问题异步挂起 52s → 通用「结果未知」；同步路径 0.68s 报 `database_unavailable`。
**修复后**（本轮 E2E）：同类故障 55.7s 内进入明确终态 `TT_AI_50401`；正常检索 13s 内 `succeeded` + 真实卡片；重复提交/冲突/密钥/租约全部正确。
这证明「用户看到的 AI 对话异常」的代码侧放大链路已被修复，且真实运行链可复现、可追踪。
