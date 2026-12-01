# Phase P3-R · R5 AI 成果评价 SSE 长序列与并发修复（CR-01 / CR-02）

> 本文属于**成果评价 SSE 流式链路**，与 AI 对话（R0–R4）是两套子系统，不互相替代。
> 详细取证见 `tech-transfer-service/docs/engineering/phase-p3-r/evidence/r5-eval-stream-reliability-fix.md`。

## 1. 修复的缺陷

| 缺陷 | 根因 | 修复 |
|---|---|---|
| 超 512 事件丢失（CR-01） | 消费端用绝对累积 Offset，Redis List 被 `LTRIM -512 -1` 裁剪后下标相对化 | 事件序号与 List 下标解耦，窗口丢失可检测，终态事件不因裁剪永久丢失，DB 最终结果保持权威 |
| 旧执行者写事件（CR-02） | `open/push_delta/finish` 先 `HGETALL` 校验再无条件 Pipeline 写入，存在 TOCTOU | 检查 execution_id / terminal / 事件序号 / 写事件 / 裁剪 / 快照 / TTL / 发布纳入 Lua 原子操作；`open()` 不允许旧 execution_id 重置围栏 |

## 2. 本轮追加修复：flaky 三层叠加（测试先行）

前序全量 E2E 发现 4096 事件推送偶发失败，定位三层叠加根因：

1. `_get_redis()` 每次调用新建客户端/TCP 连接 → 4096 次推送耗尽 Windows 临时端口（~3760 次后间歇失败）；
2. `open/push_delta/finish` 的 `except Exception` 吞掉写异常仍返回 True → Redis 流静默缺事件（取证：push 全成功但 `event_seq=3760/4096`、terminal 未持久化）；
3. 订阅端 `_drain_redis_list` 一次读异常即永久放弃（`self._redis=None`）→ 停摆。

修复：客户端缓存单例 + `_reset_redis` 重建；`_redis_write_retry`（普通 2 次/终态 3 次）；写路径双语义（`_Channel.redis_ok`：曾健康后失败→如实 False + 进程内兜底广播；从未成功→优雅降级 True）；读路径连续 3 次失败才放弃。

**性能红利**：4096 推送 12.2s → 0.4s。

## 3. 长序列测试覆盖

`tests/test_eval_stream_reliability.py` + `tests/test_eval_stream_cross_process.py`：

- 事件数：1 / 511 / 512 / 513 / 1024 / 4096；
- 订阅速度：快于生产者 / 慢于生产者 / 队列溢出；
- 中断：中途断开、终态前重连、终态后重连、TTL 到期、Redis 临时不可用；
- 竞争：两个生产者、旧 Execution ID 迟到；
- 真实 HTTP SSE Endpoint + Worker/API 独立进程（非同进程函数调用）。

## 4. 验证结果

- 诊断 10/10、组合循环 6/6×2、全量回归 150 passed（基线 1 failed/146）；
- 证据：`r5-flaky-rootcause-silent-write-loss.json`（event_seq 停在 3760 的取证）、`r5-eval-stream-reliability-fix.md`。
- 评测/诊断脚本：`_diag_eval_flake.py`（一次取证锁定根因）。
