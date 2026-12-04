-- Phase P5-P8-R1 Batch B (B02/B03): pgvector 扩展、vector(64) 列与 HNSW 索引、异步 Embedding 任务队列

DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS vector;
EXCEPTION
    WHEN OTHERS THEN
        NULL;
END $$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        ALTER TABLE ai_embedding_record
            ADD COLUMN IF NOT EXISTS embedding_vec vector(64);
        CREATE INDEX IF NOT EXISTS idx_ai_embedding_vec_hnsw
            ON ai_embedding_record
            USING hnsw (embedding_vec vector_cosine_ops);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS ai_embedding_job (
    id BIGSERIAL PRIMARY KEY,
    entity_type VARCHAR(32) NOT NULL,
    entity_id BIGINT NOT NULL,
    trigger_source VARCHAR(32) NOT NULL DEFAULT 'publish',
    content_hash VARCHAR(64),
    model_version VARCHAR(64) NOT NULL DEFAULT 'hash-ngram-v1',
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    worker_id VARCHAR(96),
    lease_expires_at TIMESTAMPTZ,
    next_retry_at TIMESTAMPTZ,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_embedding_job_claim
    ON ai_embedding_job (status, next_retry_at, created_at);

CREATE INDEX IF NOT EXISTS idx_ai_embedding_job_entity
    ON ai_embedding_job (entity_type, entity_id, model_version, status);
