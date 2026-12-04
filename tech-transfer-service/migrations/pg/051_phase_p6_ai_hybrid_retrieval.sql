-- Phase P6 (D02/D03/D08): 语义向量索引记录表与离线/上线评测快照表

CREATE TABLE IF NOT EXISTS ai_embedding_record (
    id BIGSERIAL PRIMARY KEY,
    entity_type VARCHAR(32) NOT NULL,
    entity_id BIGINT NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    model_version VARCHAR(64) NOT NULL,
    dims INTEGER NOT NULL,
    embedding_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(24) NOT NULL DEFAULT 'pending',
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ai_embedding_entity_model UNIQUE (entity_type, entity_id, model_version)
);

CREATE INDEX IF NOT EXISTS idx_ai_embedding_entity_status
    ON ai_embedding_record (entity_type, status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_ai_embedding_content_hash
    ON ai_embedding_record (content_hash);

CREATE TABLE IF NOT EXISTS ai_retrieval_eval_snapshot (
    id BIGSERIAL PRIMARY KEY,
    dataset_version VARCHAR(64) NOT NULL,
    engine_version VARCHAR(64) NOT NULL,
    recall_at_5 DOUBLE PRECISION,
    recall_at_10 DOUBLE PRECISION,
    recall_at_20 DOUBLE PRECISION,
    precision_at_5 DOUBLE PRECISION,
    ndcg_at_5 DOUBLE PRECISION,
    ndcg_at_10 DOUBLE PRECISION,
    mrr DOUBLE PRECISION,
    hard_constraint_violation_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    zero_result_accuracy DOUBLE PRECISION,
    passed BOOLEAN NOT NULL DEFAULT FALSE,
    report_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
