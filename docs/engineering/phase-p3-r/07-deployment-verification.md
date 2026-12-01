# Phase P3-R · 部署验证与生产侧待执行清单

> 本文区分「本会话已验证」与「需生产机权限执行（BLOCKED）」两类状态，不伪造生产 PASS。

## 1. 本地/受控环境已验证

| 项 | 状态 | 证据 |
|---|---|---|
| 后端全量回归 | PASS | 2598 passed / 142 skipped / 0 failed（pytest -q） |
| AI Agent 测试 | PASS | 166 passed / 67 subtests passed |
| 前端 AI 对话测试 | PASS | 59/59（node --test 4 个 AI 对话测试文件） |
| 真实 PG 业务事件测试 | PASS | `SMS_TEST_POSTGRES=1` 14/14（test_business_events_real.py） |
| 迁移链全新库重放 | PASS | 001..043 → 台账 043，Schema Gate 真实通过 |
| 全栈 E2E（真实 PG + 独立 Agent/Worker + Fake LLM） | 见 `03-ai-chat-e2e-evidence.md` | `tools/e2e_chat_chain.py` |
| 本机 PG / Redis 进程 | PASS | PostgreSQL 18.6 :5432、Redis :6379 监听 |
| R9 埋点静态+实库 | PASS | AST 10/10 + 真实 PG 4/4 |

## 2. 启动清单（R1.5，代码侧已修复）

统一服务清单已写入 `watchdog.sh` / `start_services.sh` / `install_watchdog.sh` / `com.nanshan.watchdog.plist`：

```
tech-transfer-api       → uvicorn app:app
ai-agent                → uvicorn app.main:app（nanshan-ai-agent）
ai-chat-worker          → python tools/run_ai_chat_worker.py
ai-evaluation-worker    → python tools/run_ai_worker.py
security-maintenance    → API lifespan 内独立调度（Delivery Consumer 与零外呼维护分离）
```
每个服务独立 PID / 日志 / start/stop/restart/status/health/logs；有界重启退避；配置错误明确失败原因。
`watchdog.sh service <name> <action>` 可单服务管理。

## 3. 生产机待执行清单（BLOCKED — 需生产机访问权限）

### R1.2 进程核查
```bash
ps aux | grep -iE "uvicorn|run_ai_chat_worker|run_ai_worker|python"
```
逐项确认：FastAPI API / AI Agent / AI Chat Worker / AI Evaluation Worker / Security Maintenance / Redis / PostgreSQL 均存在；正确解释器、工作目录、配置文件、最新代码、同一业务库；无重复 Worker；无「进程在但无任务消费能力」。禁止按端口误杀非本项目进程。

### R1.3 Worker 健康命令
```bash
cd tech-transfer-service
python tools/run_ai_chat_worker.py --health
```
预期四项全 true：`configured / database / worker / agent`。逐项解释；`worker=false` 查心跳；`agent=false` 查 `/internal/ai/ready`（服务密钥、容量、预算、模型配置）。禁止改健康判断为无条件 true。

### R1.4 真实库脱敏 SQL（先查表结构再执行）
```sql
-- Worker 心跳
SELECT worker_id, heartbeat_at, agent_reachable, capacity,
       EXTRACT(EPOCH FROM (clock_timestamp() - heartbeat_at)) AS heartbeat_age_seconds
FROM ai_chat_worker ORDER BY heartbeat_at DESC;
-- 执行槽位
SELECT slot_id, execution_id, lease_until FROM ai_chat_execution_slot ORDER BY slot_id;
-- 任务状态分布
SELECT status, stage, COUNT(*) AS task_count FROM ai_chat_turn GROUP BY status, stage;
```
重点：心跳是否超阈值、容量是否与 API 配置一致、过期槽位、长期 queued/running、Worker 退出但租约未回收。**不得手工改任务为 succeeded 或删任务。**

### R2.2 配置契约核对
核对生产 `.env`：`AI_CHAT_RUNS_ENABLED` / `AI_CHAT_STREAM_URL`（容器/跨机部署时不得用 127.0.0.1 指向错误服务）/ `AI_INTERNAL_SERVICE_KEY`（与 Agent 一致）/ `AI_CHAT_GLOBAL_SLOTS`（与 Agent capacity 一致）/ 租约相关秒数。**禁止用示例值覆盖真实配置、禁止删除服务间认证。**

### R0.4 浏览器 Network 取证
H5 实际地址、前端构建 SHA、脱敏账号、API Base URL、`Prefer: respond-async`、`turnId`、HTTP Status、业务 Code/Message、generation/stage/stageSeq/pollAfterMs、是否持续轮询/收到终态、JS Exception。禁止记录 JWT/Cookie/API Key/私有对话。

## 4. 发布链路（R11.6）

```
固定 Git SHA → CI 全绿（含新增 E2E 门禁）→ 构建制品 → 配置校验 →
数据库兼容校验 → 服务启动 → Worker 健康检查 → AI 对话 Smoke Test →
用户端真实交互 → 发布记录
```
生产发布/重启需明确授权。当前会话**未部署生产**，不宣称生产环境已修复。

## 5. 本轮 Git 基线

- 基线 HEAD：`b6081484ea5343f81e69c1d3e6535b9e229ebed9`（github/main，与任务书一致）；
- 分支：`fix/phase-p3-r-runtime-reliability`；
- `origin` 指向 gitee 镜像（`66a3908...`，与 github 不同步），以 github 为准；
- 所有改动保留为未提交工作树，未覆盖任何已有工作。
