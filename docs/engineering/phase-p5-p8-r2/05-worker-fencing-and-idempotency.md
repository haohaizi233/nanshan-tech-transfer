# 05 — Worker Fencing Tokens, Idempotency & Quota Atomicity

- **Migration**: `tech-transfer-service/migrations/pg/059_phase_p5_p8_r2_worker_fencing_and_notifications.sql` (`execution_version` on `bidirectional_match_task` & `ai_embedding_job`, `notification_daily_quota` table).
- **Fencing Token**: `match_worker.py` and `embedding_worker.py` atomically increment `execution_version` on claim and require `status = 'running' AND COALESCE(worker_id, '') = %s AND execution_version = %s` on all completion/retry updates (with `SAVEPOINT sp_emb_fence` rollback on `embedding_worker.py` and zero notification emission when fenced out).
- **Idempotency & Quota**: `create_or_get_match_task()` uses `INSERT ... ON CONFLICT (idempotency_scope, idempotency_key) DO NOTHING RETURNING *`; `dispatch_transfer_notification()` uses `ZoneInfo("Asia/Shanghai")` + atomic `notification_daily_quota` inside `SAVEPOINT sp_notif_quota`.
- **Verification Status**: **PASS** (`test_phase_p5_p8_r2_batch_c_worker_fencing.py`).
