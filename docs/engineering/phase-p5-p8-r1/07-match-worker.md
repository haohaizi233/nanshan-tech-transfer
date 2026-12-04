# P5-P8-R1 Batch C：双向匹配异步 Worker 与发布触发机制（C01–C02）

## 1. 数据库扩展（Migration `056`）

`tech-transfer-service/migrations/pg/056_phase_p5_p8_r1_match_worker_and_ops.sql` 为 `bidirectional_match_task` 增加 Worker 生命周期字段：
- `attempts` / `max_attempts`
- `worker_id` / `lease_expires_at` / `next_retry_at`
- `error_message` / `started_at` / `completed_at` / `cancelled_at`
- 认领索引 `idx_bidirectional_match_claim (status, next_retry_at, lease_expires_at, id)`

## 2. Worker 实现与认领恢复机制

- 模块：`tech-transfer-service/modules/transfer_ops/match_worker.py`
- 启动入口：`tech-transfer-service/tools/run_match_worker.py`
- 认领逻辑：`claim_next_match_tasks()` 使用 `FOR UPDATE SKIP LOCKED` 认领到期 `queued` 任务或 `lease_expires_at < NOW()` 的超时 `running` 任务。
- 执行逻辑：`process_match_task()` 读取已发布的成果/需求及对向已发布候选集，调用 `compute_bidirectional_matches()` 计算并写回 `results_json` 与 `matched_count`。
- 失败退避：异常时按指数退避重置为 `queued` 并设置 `next_retry_at`，达到 `max_attempts` 后标记为 `failed`。
- 通知联动：命中候选且存在接收人时通过 `dispatch_transfer_notification()` 写入站内通知。

## 3. 发布事件自动入队（C02）

在 `modules/admin/service.py` 的 `review_achievement()` 与 `review_demand()` 审核通过（`to_status == 'published'`）分支中，调用 `enqueue_match_task_for_publish()` 自动幂等入队双向匹配任务。
