# Phase P3-R · R1/R2 运行时与链路修复

> 本文与 `00-runtime-incident-analysis.md`（根因取证）配套，记录 AI 对话真实故障的修复内容。
> 根因：`nanshan-ai-agent` 检索层 PostgreSQL 连接间歇不可用/挂起（`INC-2026-11-30-AICHAT-001`，CONFIRMED + REPRODUCED）；
> 放大机制：异步链路把结构化失败降级为「52s 挂起 + 通用未知错误」。
> 本文所有结论均有测试/E2E 证据支撑，不虚构生产环境状态。

## 1. 修复范围与文件

| 阶段 | 文件 | 关键修复 |
|---|---|---|
| R1 | `tech-transfer-service/modules/ai/chat_runs.py` | 错误目录 `_ERROR_OUTCOMES` / `error_outcome` / `failure_payload`；心跳新鲜度阈值由硬编码 15s 改为 `max(AI_CHAT_REAP_SECONDS*3, 15)`，避免与心跳周期失配导致正常 Worker 被误判下线 |
| R1 | `tech-transfer-service/tools/run_ai_chat_worker.py` | 主循环异常隔离（单个 Future 异常不终止主循环）、`_future_status` 回收、有界优雅退出；配置错误明确失败原因 |
| R1 | `watchdog.sh` / `start_services.sh` / `install_watchdog.sh` / `com.nanshan.watchdog.plist` | 统一服务清单 `tech-transfer-api` / `ai-agent` / `ai-chat-worker` / `ai-evaluation-worker`；独立 PID/日志/start/stop/restart/status/health/logs；`run_ai_chat_worker.py` 首次纳入部署管理（此前 `run_ai_worker.py` 是评价 Worker，不能替代） |
| R2 | `nanshan-ai-agent/app/internal_stream.py` | `_failure_reason()` 保留 `agentReason`/`reason`（token 白名单校验）；LLM 层映射 `llm_error`；修复 `except` 处理器缺少 `logging` 导入的 NameError——该 bug 使终结事件拖到 deadline 才以 timeout 交付（52s 挂起的直接放大器） |
| R2 | `tech-transfer-service/modules/ai/chat_runner.py` | `StreamError.reason` + `_AGENT_REASON_MAP` 分类落库，不再一律 `TT_AI_50301` 通用错误 |
| R2 | `routes/ai.py` / `chat_context.py` / `provider.py` | 契约与隐私保护对齐（见 `08` 与 R8 证据） |

## 2. 错误分类落库（R2 核心）

修复前：所有 Agent 失败 → `finish_run(error="本轮执行已中断，结果未知，请重新发起提问")`，errorCode 固定 `TT_AI_50301`。
修复后：按 `agentReason` 结构化映射：

| 场景 | errorCode | 用户可见文案 |
|---|---|---|
| Agent 检索库不可用 | `TT_AI_50302`（知识检索不可用） | AI 服务暂时不可用，请稍后重试 |
| LLM 调用失败 | `TT_AI_50201` | AI 服务暂时不可用，请稍后重试 |
| 执行预算耗尽 / LLM 挂起 | `TT_AI_50401`（执行超时） | AI 助手响应超时，请稍后重试 |
| Agent 整体下线 | `TT_AI_50301` | AI 助手暂时不可用，请稍后重试 |

E2E `S5b`（TT_AI_50201）、`S5c`（TT_AI_50401 有界 55.9s）、`S6`（TT_AI_50301）逐一验证（见 `03-ai-chat-e2e-evidence.md`）。

## 3. Agent 内部 Ready 协议（R2.3）

Chat Worker 依赖 `GET /internal/ai/ready`（`X-AI-Service-Key`）的严格探测：
`HTTP 200` + `schemaVersion==1` + `capacity == AI_CHAT_GLOBAL_SLOTS` + `executionBudgetSeconds` 达标 + `modelConfigured==true`。
普通 `/health` 200 不代表 Chat 就绪——这正是「普通后端日志正常但 AI 对话异常」的原因之一。
R7.4 版本一致性测试通过独立子进程真实探测该接口（含错误密钥 401 断言）。

## 4. 测试证据

- `tests/test_ai_chat_runtime_reliability.py`：25/25 passed（错误分类、心跳阈值、租约/CAS 不变量、Future 回收）。
- `nanshan-ai-agent/tests/test_internal_stream.py`：5 项 fail→pass（错误原因透传 + NameError 修复，执行耗时 66s→1.1s）。
- 全量后端回归：2598 passed / 142 skipped / 0 failed；Agent：166 passed / 67 subtests passed。
- 测试命令（可复现）：
  ```bash
  cd tech-transfer-service && .venv/python -m pytest tests/test_ai_chat_runtime_reliability.py -q
  cd nanshan-ai-agent && .venv/python -m pytest tests/test_internal_stream.py -q
  ```

## 5. 部署侧遗留（BLOCKED，非代码缺陷）

生产机进程核查、直连生产库脱敏 SQL、浏览器 Network 级取证需生产机权限，当前会话无访问权限，清单见 `07-deployment-verification.md`。
代码侧已确保：即使 Agent 检索库再次抖动，用户也会在**有界时间**内看到**明确的结构化错误**，而非「无限生成中 / 结果未知」。
