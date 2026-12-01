# R5 评价流可靠性收敛 — 修复证据（2026-11-30）

## 1. 缺陷现象（可复现取证）

`tests/test_eval_stream_reliability.py::test_long_sequence_slow_consumer_recovers_full_text[4096]`
约 1/4 概率失败（两种形态）：

- **形态 A（停摆）**：文本只恢复到中途（如「片段0..3728;片段3729;片段3913;」后停止），
  terminal 永不达，`_collect` 耗尽 60s deadline；
- **形态 B（缺口）**：重建文本中部缺片段（截断/重复）。

独立取证脚本（10 次循环内必现）留档：`r5-flaky-rootcause-silent-write-loss.json`，
决定性事实：

| 指标 | 值 | 含义 |
|---|---|---|
| `push_fail_count` | 0 | 生产者**全部**返回成功 |
| `meta.event_seq` | 3760 | 实际只有 3760/4096 条 delta 落入 Redis |
| `meta.terminal` | 缺失 | finish 返回 True 但终态**未持久化** |
| 订阅终态 | null（60s 超时） | 订阅端因缺 terminal 永久停摆 |

## 2. 根因链（三层叠加）

1. **连接 churn（触发器）**：`_get_redis()` 每次调用新建 `redis.Redis.from_url(...)`
   → 每次 push 一条全新 TCP 连接用完即弃。4096 次推送 = 4096 次连接建立/销毁，
   Windows 下触发临时端口/TIME_WAIT 耗尽，约 3760 次后连接开始间歇失败。
2. **静默写丢失（数据损坏）**：`open/push_delta/finish` 的 `except Exception` 把
   `_redis_write` 异常吞掉后照常返回 True（`logger.debug` 级日志），
   Redis 流缺事件而所有调用方毫不知情 → 订阅端文本出现静默缺口。
3. **订阅侧一击即死（放大器）**：`_drain_redis_list` 一次读异常即 `self._redis=None`
   永久放弃，且退化 q 未注册进 `ch.subs`，同进程事件也收不到 → 永久停摆。

修复前性能旁证：4096 次推送 12.2s（连接建立开销）；修复后 0.4s（约 30 倍）。

## 3. 修复（测试先行：3 个确定性回归测试先红后绿）

新增测试（`tests/test_eval_stream_reliability.py`，注入确定性故障的 `_FlakyRedis`）：

- `test_transient_write_failure_is_retried_and_loses_nothing` — 红：片段1 静默丢失；绿：重试吸收零丢失
- `test_transient_read_failure_does_not_kill_subscription` — 红：读故障后订阅收不到任何事件；绿：重建连接恢复
- `test_finish_reports_failure_when_terminal_cannot_persist` — 红：finish 谎报成功；绿：如实返回 False 且 meta 无半截状态

实现（`modules/ai/eval_stream.py`）：

1. `_get_redis()` 进程级缓存单例（`max_connections=16`、`health_check_interval=30`），
   连接故障经 `_reset_redis()` 重建；
2. `_redis_write_retry()`：写失败即重建连接重试（普通写 2 次、终态写 3 次），
   重试耗尽抛异常，禁止吞异常谎报；
3. 写路径双语义（`_Channel.redis_ok` 区分）：
   - **流曾健康后失败（中途损坏）**：如实返回 False（事件未入流），同时仍广播进程内防悬挂；
   - **Redis 全程不可用（从未成功）**：优雅降级进程内总线返回 True
     （沿用 `test_eval_stream_falls_back_gracefully_when_redis_unavailable` 契约）；
4. `_drain_redis_list` 读故障重试 + 重建连接，连续 3 次失败才放弃（不再一击即死）。

## 4. 验收结果（本地真实 PG 127.0.0.1:5432 + Redis 6379 db15）

| 轮次 | 对象 | 结果 |
|---|---|---|
| 1 | 诊断脚本 10 循环（修复前 4 内必现） | 10/10 PASS，push 0.4s |
| 2 | executor × reliability[4096] 组合循环 ×6（修复前 1/4 失败） | 6/6 PASS |
| 3 | 诊断脚本 10 循环（复验） | 10/10 PASS |
| 4 | 组合循环 ×6（全量 reliability 22 测试含 4096） | 6/6 PASS |
| 5 | 全量回归：cross_process + executor + progress + multidim + reliability | **150 passed**（基线 1 failed/146 passed） |

R5.1–R5.4 语义（事件序号不因裁剪重置 / 窗口丢失可检测 / 快照独立恢复 / 终态不可逆 /
DB 最终权威 / Lua 原子围栏 / 失败广播 DB 门 / SSE 终态核对 DB / 1·511·512·513·1024·4096
长序列快慢消费者 / 队列溢出 / TTL 到期 / Redis 暂不可用 / 两生产者竞争 / 旧 Execution ID）
均已有确定性测试覆盖，22/22 绿。
