# R6 邮件/短信异步任务可靠性 — 修复证据（2026-11-30，修复 CR-03/CR-04）

## R6.1 Worker 执行权与最终发送 CAS 原子合并（CR-03）

**缺陷**：`_verify_worker_execution_right`（sms_gateway.py:259 / email_gateway.py:317）与最终发送确认
`_set_send_state(..., "accepted", expected_owner=send_owner)`（只锚定 `auth_challenge.send_owner`）之间
隔着 3 次独立事务 + 外部 Provider 网络调用；期间 `security_delivery_request.state/execution_owner`
无人复核。若 Worker 崩溃被 `cleanup_delivery_tasks` 收敛为 unknown 或执行权被新 Worker 接管，
迟到 Worker 仍可凭旧 `send_owner` 完成 accepted CAS（发送确认越过执行权）。

**修复**（测试先行，`tests/test_delivery_state_cas.py` 先红后绿）：

- `state_machine.build_send_execution_guard()`：构造执行权守卫，无论是否存在 HTTP Idempotency-Key，
  最终发送权事务必须同时满足 **Worker Owner 合法 AND Delivery Task 状态合法 AND 任务未过期
  AND Challenge 状态合法 AND 原子事务提交成功**；有 HTTP Idempotency Claim 时追加幂等键+阶段检查
  （仅 `send_claimed`/`provider_called` 阶段允许落最终发送态）。不伪造幂等键。
- `transition_delivery_state(execution_guard=...)`：守卫并入**同一条 UPDATE** 的 EXISTS 联合谓词
  （`security_delivery_request` 的 id/state/owner/租约（`claimed_at` 等在
  `IDEMPOTENCY_EXECUTION_OWNERSHIP_SECONDS` 内）/`idempotency_expires_at`/幂等键/阶段），
  任一条件不满足则整笔不提交，失败如实分类 `execution_right_lost`（任务侧守卫成立时仍按
  Challenge 侧原因分类，保住 already_target 幂等语义）。
- sms/email 两条网关的**全部**最终发送态落库点（accepted、rejected、unknown 错误路径）均携带守卫。

**测试**（真实 PostgreSQL，隔离 schema + 033-039 迁移）：

| 用例 | 场景 | 修复前 | 修复后 |
|---|---|---|---|
| 对照复现 | 无守卫 + 任务已收敛 unknown → 迟到 Worker accepted CAS | **成功（缺陷本体）** | 对照锁定 |
| 情形 1 | 任务被 cleanup 收敛 unknown | — | execution_right_lost 拒绝 |
| 情形 2 | 执行权被新 Worker 接管（owner 不符） | — | execution_right_lost 拒绝 |
| 情形 3 | 任务租约过期（claimed_at 超时） | — | execution_right_lost 拒绝 |
| 情形 4 | 幂等 Claim 阶段不合法（pre_provider） | — | execution_right_lost 拒绝 |
| 情形 5 | 健康路径（processing+owner+租约+阶段） | — | transitioned |
| gateway 集成 | `_set_send_state` 携带守卫拒绝丢失执行权 + 健康路径不受影响 | — | 通过 |

## R6.2 持久化任务自动恢复（CR-04）

**缺陷**：`process_pending_recovery_tasks()`（sms_gateway.py）无任何运行时消费者
（唯一消费路径是易失的 FastAPI BackgroundTasks + 手动 CLI `worker-once`）；
「任务入库 → API 进程退出 → 服务恢复」后 queued 任务无人领取；且领取谓词未排除
已进入 Provider 调用的任务（存在自动重发风险）；Maintenance 与外呼职责边界靠约定。

**修复**：

- `modules/security/maintenance.py` 新增 **Security Delivery Consumer** 职责
  （`run_security_delivery_consumer_tick` / `start_security_delivery_consumer`，
  独立线程 `nanshan-security-delivery-consumer`，15s 有界批次），app.py lifespan 挂载；
  与 **Security Maintenance**（风险协调+清理，零 Provider 调用）严格分离，文档与命名固化边界。
- 领取谓词收紧：`state='queued' AND provider_called=false AND created_at > NOW()-5min`；
  unknown / 已进入 Provider 调用结果不明 / 已接受投递 / 已消费挑战 / 已过期挑战
  一律不自动重发（与 cleanup 保守收敛共同保证）。**不宣称严格 Exactly-Once 外部发送**。

**测试**（真实 PostgreSQL）：

| 用例 | 场景 | 修复前 | 修复后 |
|---|---|---|---|
| 恢复消费 | 任务入库→API 退出→服务恢复→queued 被合法领取（有界 limit=2） | 无消费者（红） | 2 领取+1 残留+下一 tick 兜完 |
| 禁止重发矩阵 | unknown/processing/completed/failed/expired/blocked + queued 但 provider_called=true | queued+provider_called 被重发（红） | 0 领取 0 外呼 |
| 职责边界 | Maintenance tick 触碰 Provider 即断言失败 | — | 零 Provider 调用（锁定） |

## R6.3 真实业务验证矩阵

自动化验证（本地真实 PostgreSQL + 真实 OTP HMAC `_hmac_code` + 真实 Step-up/风控，未绕过任何安全层；
Provider 层为受控 Mock——真实收信已由用户人工确认）：

| 验收项 | 覆盖 |
|---|---|
| OTP Challenge 持久化 | unified_auth_recovery / sms+email gateway postgres 套件（真实表） |
| 正确验证码核验 | `test_verify_challenge_success_and_grant_issuance`（真实 HMAC） |
| 错误验证码拒绝 | `test_verify_challenge_wrong_code_increments_attempt` |
| 过期拒绝 | `test_verify_challenge_expired_rejected_even_with_correct_code`（本轮新增，先验证行为正确后锁定） |
| 注册手机号确权 | `test_register_phone`（routes）+ register purpose 发送链路（sms 套件） |
| 邮箱绑定 | `test_email_first_binding`×4 + `test_email_binding_security`×3（含强 Step-up/grant 撤销/冲突） |
| 密码恢复授权消费 | `test_complete_recovery_atomic_transaction` / `consumed_grant_rejected` |
| 新密码登录 | complete_recovery 流程内断言 |
| 旧会话撤销 | `test_session_version_rejection_after_invalidation` / `revoke_all_sessions` |

**待用户授权执行**（拓扑约束：开发机≠生产机，禁擅自生产操作）：
「使用受控账号并获取实际发送授权」的真实收发联调一次（真实 Provider 凭证 + 受控手机号/邮箱），
逐项打勾上述矩阵；执行前不向真实 Provider 发送任何消息。

## 回归结果

- 新增/相关：`test_delivery_state_cas.py` 7 项（5 新增全绿）+ `test_unified_auth_recovery.py` 61 全绿；
- 相关回归：执行权/幂等/gateway 7 文件 40 passed（10 skip 为 Redis 环境门），
  短信邮件恢复链路 9 文件 97 passed——无回归。
