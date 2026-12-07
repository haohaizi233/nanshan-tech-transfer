-- Phase P5-P8-R2 Batch C (C01-C04): Worker 执行权 fencing token 与通知原子每日限额

ALTER TABLE bidirectional_match_task
    ADD COLUMN IF NOT EXISTS execution_version BIGINT NOT NULL DEFAULT 0;

ALTER TABLE ai_embedding_job
    ADD COLUMN IF NOT EXISTS execution_version BIGINT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS notification_daily_quota (
    user_id BIGINT NOT NULL,
    quota_date DATE NOT NULL,
    sent_count INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, quota_date)
);
