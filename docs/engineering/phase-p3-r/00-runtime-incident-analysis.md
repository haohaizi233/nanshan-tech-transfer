# Phase P3-R · R0 运行时故障根因分析

> Incident ID：`INC-2026-11-30-AICHAT-001`
> 取证时间：2026-11-30 17:15 ~ 17:35 (GMT+8)
> 取证方式：受控测试账号（mock bootstrap，`local-dev-ticket-r0-probe-001`，userId 脱敏）沿真实 turnId 追踪完整任务生命周期；探针脚本 `.workbuddy/tmp/r0_probe.sh`、`.workbuddy/tmp/r0_probe2.sh`（输出脱敏，不含 JWT/Cookie/密钥）
> 状态标注约定：`CONFIRMED`（已确认）/ `REPRODUCED`（已复现）/ `SUSPECTED`（疑似）/ `NOT REPRODUCED`（未复现）/ `BLOCKED`（无法验证）

---

## 1. Observed Symptom（用户可见现象）

用户反馈：**后端日志正常，AI 对话功能出现异常**。

受控复现（`REPRODUCED`，2026-11-30 17:15:58，线上 https://inanshan.sjhcip.com）：

- 检索类问题（「帮我查找人工智能相关的科技成果。」）经异步 durable chat 链路提交后，任务在 `retrieving` 阶段**挂起约 52 秒**后进入失败终态，用户看到的失败文案为通用兜底句：
  > 本轮执行已中断，结果未知，请重新发起提问
- 同一问题经同步旧路径（无 `Prefer: respond-async`、无 turnId）在 **0.68 秒**内返回业务错误 `TT_AI_50301`，`details={"layer":"agent","agentStatus":503,"reason":"database_unavailable"}`。
- 非检索类问题（「你好」）经同一异步链路**秒级成功**。

**间歇性（flapping）定性**（`CONFIRMED`，2026-11-30 17:33~17:34 复测）：

- 同一检索问题、同一同步路径 **成功返回 10 条成果卡片**（含 id=143 等真实成果）。
- 同一检索问题、同一异步路径（turnId=`r0-probe-1796031268`）**13 秒内完整成功**：`queued → retrieving → reranking → succeeded`，`stageSeq=7`，reply 82 字符，cards=10，历史正常。

结论先行：**AI 对话调用链本身工作正常；故障源于 AI Agent 检索层数据库连接间歇性不可用/挂起**，而链路将该故障降级为「52 秒挂起 + 通用未知错误」或「秒级 503」，用户感知即「AI 对话功能异常」。

---

## 2. Build SHA / 版本指纹

| 组件 | Build SHA / 版本 | 状态 | 依据 |
|---|---|---|---|
| Frontend Build SHA | UNKNOWN（H5 由生产机 uni-app dev server :5173 提供，无制品 SHA） | `SUSPECTED` | frpc 映射 `nanshan-h5:127.0.0.1:5173`；探针经 `/h5/` 入口可达 |
| Backend Build SHA | 区间 `(8f60915, 8c214ea)`，即 2026-10-20 之后、2026-11-27 之前 | `CONFIRMED` | 响应含 `referenceSupported:true`（`8f60915` 引入 durable chat）；`GET /health/version`、`/health/live`、`/health/ready` 均 404（`8c214ea`/`1c3e47d` 引入） |
| Agent Build SHA | UNKNOWN；行为与仓库 `nanshan-ai-agent/app/main.py` 一致 | `SUSPECTED` | 同步 503 detail 结构 `{"layer":"agent","agentStatus":503,"reason":"database_unavailable"}` 与 `_search` 异常映射（`HTTPException(503, agentReason=database_unavailable)`）逐字段吻合 |
| Worker Build SHA | UNKNOWN；行为与仓库 `chat_runner.execute_run` 兜底文案逐字吻合 | `CONFIRMED` | 失败文案「本轮执行已中断，结果未知，请重新发起提问」= `chat_runner.py:262` 硬编码兜底 |

> 生产运行**旧构建**（早于 P3-A/P3-E 的分层健康探针与 Schema Gate 042/043），这是取证时无法用 `/health/version` 直接定位版本的原因，也是 Contributing Factor 之一。

## 3. Database Schema Status

- 仓库迁移台账最新：`043_business_events.sql`；durable chat 结构由 `023/026/029` 等迁移提供（`ai_chat_turn / ai_chat_session / ai_chat_message / ai_chat_worker / ai_chat_execution_slot / ai_chat_tombstone`）。
- 生产库实际状态：**结构可用（`CONFIRMED`）**——探针全程走通 `submit_run`（INSERT turn）、`update_stage`（stage/stage_seq 递增）、`_finish_run`（status 终态 + 消息持久化）、`GET /ai/chat/messages`（历史回读 12 条消息），证明 durable chat 五张表读写正常。
- 直连生产库脱敏 SQL（`ai_chat_worker` 心跳 / `ai_chat_execution_slot` / `ai_chat_turn` 分布）：**`BLOCKED`** ——开发机无法直达生产数据库（本机 `.env` 指向 127.0.0.1；生产检索库配置指向内网主机，详见 §6；候选远程 PG `183.36.37.85:19258` 握手即断，非本项目库）。R1.4 的 SQL 取证清单已写入 `07-deployment-verification.md`，待生产机执行。

## 4. Affected Turn ID 与 Request Trace（真实生命周期）

### 4.1 故障样本（REPRODUCED）

```
turnId = r0-probe-1796030158        （受控测试账号 userId 已脱敏）
message = 帮我查找人工智能相关的科技成果。
```

| 时刻 (GMT+8) | 环节 | 证据 |
|---|---|---|
| 17:15:58 | `POST /ai/chat`（`Prefer: respond-async` + turnId） | **HTTP 202，0.096s**；`status=running, stage=queued, stageSeq=0, pollAfterMs=2000, referenceSupported=true` → 提交协议、鉴权、`submit_run`、`ai_chat_turn` 持久化全部正常 |
| 17:15:59 | `GET /ai/chat/turns/{turnId}` poll#1 | `stage=retrieving stageSeq=4` → **Worker 已领取任务、Slot/Lease 已分配、Agent 内部流已推进到业务检索阶段** |
| 17:16:01 ~ 17:16:51 | poll#2 ~ poll#22 | `stage=retrieving stageSeq=4` **持续 52 秒无推进**（Agent 检索层挂起） |
| 17:16:54 | poll#23 | `status=failed stage=failed stageSeq=5 replyLen=20`（执行预算 ~55s 耗尽，`chat_runner.execute_run` 兜底 `finish_run(error=...)`） |
| 事后 | `GET /ai/chat/messages` | 历史含 user 问题 + assistant「本轮执行已中断，结果未知，请重新发起提问」→ 终态持久化、历史链路正常 |

### 4.2 对照实验 A —— 同步路径（REPRODUCED，~17:26）

```
POST /ai/chat（无 Prefer、无 turnId，同一 message）
→ HTTP 503 / TT_AI_50301，耗时 0.68s
→ details = {"layer":"agent","agentStatus":503,"reason":"database_unavailable"}
```

FastAPI `_forward_to_agent` 如实透传了 Agent 的 503 与 `agentReason=database_unavailable`。
**即 Agent 检索层数据库故障在同步路径 0.68 秒即暴露；同一故障在异步路径被掩埋 52 秒并泛化为「结果未知」。**

### 4.3 对照实验 B —— 非检索问题（CONFIRMED）

```
POST /ai/chat（Prefer: respond-async + turnId）message=你好
→ 202 → 秒级 succeeded
```

→ durable 执行链（Worker 领取 / Execution Slot / Lease / 内部流 / finish_run / 轮询协议）**全部健康**，排除「Worker 缺失 / 协议损坏 / 持久化故障」。

### 4.4 间歇性复测（CONFIRMED，17:33~17:34）

```
A) 同步路径，同一检索 message → 成功：10 张成果卡片（真实数据，如 id=143「云冕：工业人工智能大模型」）
B) 异步路径，turnId=r0-probe-1796031268，同一检索 message
   → 202 (0.097s) → poll#2 stage=reranking stageSeq=5 → poll#6 status=succeeded stageSeq=7
   → replyLen=82 cards=10，全程 ~13s，历史正常
```

同一请求在 17:15 失败、17:34 成功 → **故障为间歇性**，与 Agent 检索库连接的可达性抖动一致。

## 5. 各层状态（Database / Worker / Agent / Frontend State）

| 层 | 状态 | 证据 |
|---|---|---|
| Database State | 健康（durable chat 表读写正常）；**Agent 检索所依赖的数据库连接间歇性不可用** | §3、§4；`ai_chat_turn` 全生命周期读写成功，而 Agent 检索报 `database_unavailable`/挂起 |
| Worker State | 健康（任务被领取、阶段序号单调递增、租约续期、终态正确落库、Slot 释放后可复用） | §4.1 stageSeq 0→4→5 推进；§4.3 秒级完成；`chat_runner` 兜底路径按设计触发 |
| Agent State | **故障边界**：`/internal/ai/chat/stream` 检索阶段间歇失败/挂起；同步 `/api/ai/chat` 明确抛 `agentReason=database_unavailable` | §4.1/§4.2/§4.4 |
| Frontend State | 轮询协议正确（`pollAfterMs=2000` 生效、终态展示、历史恢复可用）；**但 `waitForTurnStatus()` 对非 `chat_history_cleared` 错误静默继续轮询**（R3.2），503/网络/协议错误会被表现为「一直生成中」 | `ai-match.vue:885-932`（源码审计，见 §7 CF-6） |

## 6. Confirmed Root Cause（已确认根因）

**主根因（`CONFIRMED` + `REPRODUCED`）：**

> **nanshan-ai-agent 检索层所依赖的 PostgreSQL 连接间歇性不可用/挂起**（配置指向的数据库主机连接被拒或黑洞）。
> 该故障发生在「AI Agent 内部流 → 业务检索」这一实际调用边界上。

证据闭环：

1. 同步路径 Agent 直接给出结构化原因 `reason=database_unavailable`（0.68s）；
2. 异步路径同一问题在 `retrieving` 阶段挂起到执行预算耗尽（52s）后由兜底逻辑终结；
3. 非检索问题走同一 Worker/流/持久化链路秒级成功 → 故障唯一定位在检索数据依赖；
4. 17:34 后同一请求两个路径均恢复正常 → 间歇性，符合网络/连接层抖动特征；
5. 开发机上同仓 `nanshan-ai-agent/.env` 的 `DB_HOST=192.168.2.79` 从本机探测 **connection refused**（生产 Agent 实际配置在生产机上，无法直读；行为与其检索库不可达一致）。

**故障放大机制（`CONFIRMED`，代码级，属修复对象）：**

故障发生后，durable chat 链路把「结构化失败」降级为「通用未知错误」，并且不区分「挂起」与「快速失败」：

1. `nanshan-ai-agent/app/internal_stream.py` `execute()`：`except Exception` 把 `HTTPException(503, {agentReason: database_unavailable})` 一律映射为 `error` 事件 `reason="execution_failed"`，**丢弃 agentReason / 用户可读原因**；
2. `tech-transfer-service/modules/ai/chat_runner.py` `consume_stream()`：收到 `error` 事件仅 `raise StreamError("agent error")`，**丢弃 reason**；
3. `chat_runner.execute_run()` 兜底：一律 `finish_run(error="本轮执行已中断，结果未知，请重新发起提问")`，errorCode 固定 `TT_AI_50301`；
4. 检索挂起时 Agent 流不再产出任何事件，Worker 只能等满执行预算（min(55s, …)）才终结 → 用户盯 52 秒失败轮。

## 7. Contributing Factors（伴随因素）

| # | 因素 | 证据 | 处置 |
|---|---|---|---|
| CF-1 | Agent 检索库配置/网络不可靠（根因载体） | §6-5 | 部署修复项：生产机修正 `nanshan-ai-agent/.env` 数据库指向并加连接就绪自检；代码侧失败降级必须可观测 |
| CF-2 | 错误原因透传链断裂（agentReason 丢失） | §6-1/2/3 | R2 修复：结构化 error 事件 + errorCode/errorMessage 映射 |
| CF-3 | 检索挂起无快速失败通道，只能等执行预算 | §4.1（52s） | R2 修复：Agent 侧数据库连接有界等待 + 流侧超时原因区分 |
| CF-4 | `watchdog.sh`/`start_services.sh` 不管理 `run_ai_chat_worker.py`（R1.1） | 源码审计：SERVICES 仅 postgres / nanshan-backend / nanshan-ai；`run_ai_worker.py` 是评价 Worker 不能替代 Chat Worker | R1 修复：统一服务清单 |
| CF-5 | `chat_runs.health_status()` 心跳新鲜度硬编码 `interval '15 seconds'`，与 `AI_CHAT_REAP_SECONDS=5` 心跳周期失配（R1.6） | `chat_runs.py:90-93` | R1 修复：由配置推导 |
| CF-6 | 前端 `waitForTurnStatus()` 仅处理 `chat_history_cleared`，其余错误吞掉继续轮询（R3.2） | `ai-match.vue:885-932` | R3 修复：显式错误分类 + 有界退避 |
| CF-7 | 生产运行旧构建（无 `/health/version|live|ready`），排障只能靠日志与猜测 | §2 | R7 修复：版本/分层健康接口；发布时升级生产制品 |
| CF-8 | 「后端日志正常」假象：FastAPI `/health` 200 仅证明 API 进程存活；故障在 Agent 进程内部的 DB 边界，普通业务日志不落 error | §4.2 的 503 只在 AI 通道出现 | R7 修复：AI Chat 专项健康诊断（Agent Reachable / Chat Worker Heartbeat / Oldest Queued/Running Age 等） |

## 8. Reproduction Steps（可复现步骤）

复现脚本：`.workbuddy/tmp/r0_probe.sh`（异步全生命周期）、`.workbuddy/tmp/r0_probe2.sh`（同步 + 非检索对照）。

```bash
# 1. 受控账号登录（mock bootstrap）
POST /api/tech-transfer/v1/auth/bootstrap  {"hostCredential":"local-dev-ticket-r0-probe-001"}
# 2. 异步检索提问（真实 turnId）
POST /api/tech-transfer/v1/ai/chat
  Prefer: respond-async
  {"message":"帮我查找人工智能相关的科技成果。","turnId":"r0-probe-<ts>"}
# 3. 沿真实 turnId 轮询至终态
GET  /api/tech-transfer/v1/ai/chat/turns/{turnId}     # 记录 status/stage/stageSeq/耗时
# 4. 对照：同步检索提问（无 Prefer/turnId）——故障期应见 0.68s 503 database_unavailable
# 5. 对照：异步「你好」——应秒级 succeeded（证明执行链健康）
# 6. 间歇性判定：间隔 10~20 分钟重复 2-5，统计失败/成功分布
```

故障态签名（用于自动回归断言）：

- 异步：`stage=retrieving` 且 `stageSeq` 停滞 ≥ 执行预算的 80%（≥44s）→ 终态 `failed`；
- 同步：503 且 `details.reason=database_unavailable`；
- 健康态：检索问题 30s 内 `succeeded` 且 `cards>0`。

## 9. Regression Test Plan（防复发回归计划）

| 层级 | 测试 | 验收 |
|---|---|---|
| L3 契约 | Agent `error` 事件携带 `agentReason`（database_unavailable/llm_error/timeout/…），`consume_stream` 保留 reason，`finish_run` 映射到结构化 `errorCode/errorMessage` | 断言错误码非泛化 `TT_AI_50301`（特定场景） |
| L4 真实 PG | Agent 检索库不可用（连接拒绝）时异步任务在有界时间内进入 `failed`，errorCode=`TT_AI_50302`（知识检索不可用），不再出现「结果未知」 | 真实 PostgreSQL + 故障注入 |
| L5 独立 Worker | Agent 挂起（只发 stage/heartbeat 不发终态）时 Worker 在执行预算内终结，errorCode=`TT_AI_50401`（执行超时） | 独立进程 Worker + Fake Agent |
| L6 HTTP E2E | CHAT-07（Agent 网络中断）/ CHAT-08（LLM 超时）/ CHAT-21（轮询 503）故障注入矩阵 | 见 `03-ai-chat-e2e-evidence.md` |
| L7 前端 | 轮询错误分类：503/404/401/网络中断各进入受控恢复，不无限转圈 | 前端测试 `ai-chat-*` |
| 门禁 | CI 增加真实运行链任务（PG+Redis+Agent 实例+独立 Chat Worker+确定性 Fake LLM） | R11.2 |

---

## 10. 与任务书判定标准的对应

- `INCIDENT_STATUS = ROOT_CAUSE_CONFIRMED`（根因已确认，具备完整请求与状态证据，见 §4/§6）
- 修复与验证状态见 `08-final-acceptance.md`（修复完成前不提前宣告 FIX_VERIFIED）
- 直连生产库 SQL、生产机进程核查、浏览器 Network 级取证：`BLOCKED`（当前会话无生产机访问权限），清单移交 `07-deployment-verification.md`，由具备生产机权限的执行者按 R1.4/R1.2 完成并回填。
