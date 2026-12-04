-- Phase P7 (E01-E07): 技术经理工作台、线索转化闭环、项目里程碑、双向匹配任务与通知偏好

CREATE TABLE IF NOT EXISTS transfer_lead (
    id BIGSERIAL PRIMARY KEY,
    source_type VARCHAR(32) NOT NULL DEFAULT 'manual',
    source_id BIGINT,
    recommendation_id VARCHAR(64),
    achievement_id BIGINT,
    demand_id BIGINT,
    org_id BIGINT,
    manager_user_id BIGINT,
    priority VARCHAR(16) NOT NULL DEFAULT 'normal',
    stage VARCHAR(32) NOT NULL DEFAULT 'new',
    next_followup_at TIMESTAMPTZ,
    summary TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_transfer_lead_overdue
    ON transfer_lead (manager_user_id, stage, next_followup_at);

CREATE INDEX IF NOT EXISTS idx_transfer_lead_rec_id
    ON transfer_lead (recommendation_id)
    WHERE recommendation_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS transfer_lead_followup (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES transfer_lead(id) ON DELETE CASCADE,
    actor_user_id BIGINT NOT NULL,
    note TEXT NOT NULL,
    from_stage VARCHAR(32),
    to_stage VARCHAR(32),
    next_followup_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS transfer_project (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT REFERENCES transfer_lead(id),
    cooperation_intent_id BIGINT,
    title VARCHAR(200) NOT NULL,
    achievement_id BIGINT,
    demand_id BIGINT,
    org_id BIGINT,
    manager_user_id BIGINT,
    status VARCHAR(32) NOT NULL DEFAULT 'initiated',
    contract_amount_wan NUMERIC(12, 2),
    risk_level VARCHAR(16) NOT NULL DEFAULT 'low',
    risk_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_transfer_project_status
    ON transfer_project (status, updated_at DESC);

CREATE TABLE IF NOT EXISTS transfer_project_milestone (
    id BIGSERIAL PRIMARY KEY,
    project_id BIGINT NOT NULL REFERENCES transfer_project(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    due_at TIMESTAMPTZ,
    status VARCHAR(24) NOT NULL DEFAULT 'pending',
    deliverable_summary TEXT,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS bidirectional_match_task (
    id BIGSERIAL PRIMARY KEY,
    idempotency_key VARCHAR(96) NOT NULL UNIQUE,
    source_type VARCHAR(24) NOT NULL,
    source_id BIGINT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    matched_count INTEGER NOT NULL DEFAULT 0,
    results_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_bidirectional_match_source
    ON bidirectional_match_task (source_type, source_id, created_at DESC);

CREATE TABLE IF NOT EXISTS notification_preference (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE,
    allow_match_alerts BOOLEAN NOT NULL DEFAULT TRUE,
    allow_followup_reminders BOOLEAN NOT NULL DEFAULT TRUE,
    daily_cap INTEGER NOT NULL DEFAULT 10,
    quiet_hours_start SMALLINT,
    quiet_hours_end SMALLINT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
