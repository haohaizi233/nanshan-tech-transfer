-- Phase P5-P8-R1 Batch A (A04): bidirectional_match_task 作用域幂等与归属审计字段

ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS actor_user_id BIGINT;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS org_id BIGINT;
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS idempotency_scope VARCHAR(96);
ALTER TABLE bidirectional_match_task ADD COLUMN IF NOT EXISTS request_digest VARCHAR(64);

UPDATE bidirectional_match_task
   SET idempotency_scope = 'legacy:' || id::text
 WHERE idempotency_scope IS NULL;

ALTER TABLE bidirectional_match_task
    ALTER COLUMN idempotency_scope SET NOT NULL;

ALTER TABLE bidirectional_match_task
    DROP CONSTRAINT IF EXISTS bidirectional_match_task_idempotency_key_key;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'uq_bidirectional_match_scoped_idem'
    ) THEN
        ALTER TABLE bidirectional_match_task
            ADD CONSTRAINT uq_bidirectional_match_scoped_idem
            UNIQUE (idempotency_scope, idempotency_key);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_bidirectional_match_actor_org
    ON bidirectional_match_task (actor_user_id, org_id, created_at DESC);
