# Phase P3-R · R6 安全异步投递 + R7 Schema/版本/健康（CR-03/04/05/06/07）

> 详细取证见 `tech-transfer-service/docs/engineering/phase-p3-r/evidence/r6-async-delivery-reliability.md` 与 `r7-version-consistency.md`。

## 1. R6 邮件短信异步可靠性（CR-03 / CR-04）

### CR-03 执行权时间窗口
- **缺陷**：`_verify_worker_execution_right` 与最终 accepted CAS 之间隔 3 事务 + 外呼，CAS 只锚定 `auth_challenge.send_owner`，迟到 Worker 仍可发送。
- **修复**：`state_machine.build_send_execution_guard()` + `transition_delivery_state(execution_guard=...)` 把「Worker Owner + 任务状态 + 租约 + 幂等键/阶段」并入同一条 UPDATE 的 EXISTS 谓词；失败如实 `execution_right_lost`；sms/email 全部最终发送态落库点（含 unknown/rejected 错误路径）均带守卫。

### CR-04 无真实消费者
- **缺陷**：`process_pending_recovery_tasks` 只有易失 BackgroundTasks + 手动 CLI 消费；且维护函数承诺零 Provider 调用。
- **修复**：`maintenance.py` 新增 Security Delivery Consumer（独立线程 15s 有界批次，app lifespan 挂载），与零外呼的 Security Maintenance 严格分离；领取谓词收紧 `state='queued' AND provider_called=false AND created_at>5min`；unknown/inflight/终态永不自动重发。**不宣称 Exactly-Once**。

### 验证
- 5 个新测试先红后绿（对照复现：无守卫时迟到 Worker CAS 成功）；过期拒绝测试转绿。
- 相关 7 文件 40 passed + 9 文件 97 passed + unified_auth 61 passed，无回归。
- `tests/test_delivery_state_cas.py` 在 CI 的 PG/Redis 集成 job 中执行。

## 2. R7 Schema / 版本 / 健康检查（CR-05/06/07）

### CR-05 Schema Gate 覆盖最新结构
- `REQUIRED_APPLICATION_SCHEMA_VERSION` 校准为 `043`；检查真实表/字段/约束/索引（含 `product_event`/`ai_chat_turn`/`ai_chat_worker`/`ai_chat_execution_slot`），安全关键约束验证定义而非仅名称。
- 全新库重放 001..043 后门禁真实通过（缺列/缺约束/失效索引均有拒绝测试）。

### CR-06 真实版本证明
- `GET /health/version` 区分 `buildCommit` / `requiredSchemaVersion` / `actualSchemaVersion`（真实迁移台账 checksum）/ `schemaCompatible` / `buildTime`；不伪造版本号。
- `tools/apply_pg_migrations.py` 维护可审计台账（version/checksum/applied_at），重放幂等。

### CR-07 分层健康检查
- `modules/ops/health_diagnostics.py`：16 项证据化清单 + 5 级就绪隔离（serviceAlive / businessReady / aiChatReady / aiEvalReady / securityDeliveryReady）。AI 层故障返回 200 不停业务、核心故障 503。
- `/health/ai-chat` 专项端点；详情仅授权管理员/内部监控可见（FRP 场景收紧：`INTERNAL_HEALTH_KEY` hmac 优先；无密钥仅本机直连 + 无转发头白名单——Python 3.13 `is_private` 把文档段判 private，已改白名单）。
- SQL 注意点：`FILTER` 必须紧跟聚合 `min(x) FILTER (...)`；诊断异常后 rollback 连接防 InFailedSqlTransaction 传染。

### 验证
- `tests/test_r7_version_consistency.py` 5 测试：迁移链 max == required；Agent 协议子进程真实探测（schemaVersion==1、错误密钥 401）；Chat/Eval Worker 同代码树锚点；H5 BASE==API_PREFIX + 信封；小程序 manifest/端口。
- `tests/test_health_diagnostics.py` + `test_migrations_fresh_replay.py`：临时库真实重放 44 迁移 → 台账 043、双门禁 True。

## 3. 生产侧待执行（BLOCKED）

生产机进程核查（`ps aux`）、直连生产库脱敏 SQL（心跳/槽位/任务分布）、配置一致性检查清单见 `07-deployment-verification.md`。这些需生产机权限，当前会话未执行，不伪造 PASS。
