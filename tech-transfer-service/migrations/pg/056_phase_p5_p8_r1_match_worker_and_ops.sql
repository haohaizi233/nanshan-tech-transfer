-- Phase P5-P8-R1 Batch C (C01): bidirectional_match_task Worker 生命周期字段与认领索引

ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS max_attempts INTEGER NOT NULL DEFAULT 3;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS worker_id VARCHAR(64);
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS error_message TEXT;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_bidirectional_match_claim
    ON bidirectional_match_task (status, next_retry_at, lease_expires_at, id);
