-- Phase P8 (F01-F05): 科技知识图谱实体别名消歧与关系治理边表

CREATE TABLE IF NOT EXISTS kg_entity_alias (
    id BIGSERIAL PRIMARY KEY,
    entity_type VARCHAR(32) NOT NULL,
    entity_id BIGINT NOT NULL,
    canonical_name VARCHAR(200) NOT NULL,
    alias_name VARCHAR(200) NOT NULL,
    source VARCHAR(32) NOT NULL DEFAULT 'confirmed_fact',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_kg_entity_alias UNIQUE (entity_type, alias_name)
);

CREATE TABLE IF NOT EXISTS kg_relation_edge (
    id BIGSERIAL PRIMARY KEY,
    src_type VARCHAR(32) NOT NULL,
    src_id BIGINT NOT NULL,
    relation_type VARCHAR(48) NOT NULL,
    dst_type VARCHAR(32) NOT NULL,
    dst_id BIGINT NOT NULL,
    relation_source VARCHAR(24) NOT NULL DEFAULT 'confirmed_fact',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    review_status VARCHAR(24) NOT NULL DEFAULT 'approved',
    evidence_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_kg_relation_edge UNIQUE (src_type, src_id, relation_type, dst_type, dst_id)
);

CREATE INDEX IF NOT EXISTS idx_kg_edge_src
    ON kg_relation_edge (src_type, src_id, review_status);

CREATE INDEX IF NOT EXISTS idx_kg_edge_dst
    ON kg_relation_edge (dst_type, dst_id, review_status);

CREATE INDEX IF NOT EXISTS idx_kg_edge_governance
    ON kg_relation_edge (relation_source, review_status);
