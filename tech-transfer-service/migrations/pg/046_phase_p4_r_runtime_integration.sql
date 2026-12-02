-- Phase P4-R: RBAC 权限执行层、Step-up 审计、策略运行时快照、全局推荐标识与可观测闭环
-- 严禁修改 045_phase_p4_system_and_ai_ops.sql，本迁移全部操作幂等且向后兼容存量数据。

-- 1. 管理员授权版本（跨进程即时撤权 / 角色变更失效）
ALTER TABLE admin_user_role
    ADD COLUMN IF NOT EXISTS authorization_version INT NOT NULL DEFAULT 1;

-- 2. AI 推荐请求全局唯一标识、策略快照绑定、场景分类与阶段轨迹
ALTER TABLE ai_chat_turn
    ADD COLUMN IF NOT EXISTS recommendation_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS strategy_version VARCHAR(64),
    ADD COLUMN IF NOT EXISTS strategy_snapshot JSONB,
    ADD COLUMN IF NOT EXISTS taxonomy_version VARCHAR(64),
    ADD COLUMN IF NOT EXISTS scene VARCHAR(32) NOT NULL DEFAULT 'chat',
    ADD COLUMN IF NOT EXISTS stage_traces JSONB NOT NULL DEFAULT '[]'::jsonb;

UPDATE ai_chat_turn
SET recommendation_id = 'rec-' || id::text
WHERE recommendation_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uk_ai_chat_turn_recommendation_id
    ON ai_chat_turn (recommendation_id)
    WHERE recommendation_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ai_chat_turn_scene_created
    ON ai_chat_turn (scene, created_at DESC);

-- 3. 推荐反馈增加全局推荐标识、用户隔离与修订历史
ALTER TABLE ai_recommendation_feedback
    ADD COLUMN IF NOT EXISTS recommendation_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS user_id BIGINT,
    ADD COLUMN IF NOT EXISTS revision INT NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS history JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX IF NOT EXISTS idx_ai_rec_feedback_rec_id
    ON ai_recommendation_feedback (recommendation_id)
    WHERE recommendation_id IS NOT NULL;

-- 4. 策略版本增加参数哈希与审核/评测证据绑定
ALTER TABLE ai_strategy_version
    ADD COLUMN IF NOT EXISTS params_hash VARCHAR(64),
    ADD COLUMN IF NOT EXISTS eval_evidence JSONB,
    ADD COLUMN IF NOT EXISTS reviewed_by BIGINT,
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS review_note TEXT;

-- 5. 行业词库版本快照表
CREATE TABLE IF NOT EXISTS ai_taxonomy_version (
    id BIGSERIAL PRIMARY KEY,
    version_no VARCHAR(64) NOT NULL UNIQUE,
    status VARCHAR(24) NOT NULL DEFAULT 'draft',
    terms_snapshot JSONB NOT NULL DEFAULT '[]'::jsonb,
    change_reason VARCHAR(255) NOT NULL DEFAULT '',
    created_by BIGINT,
    published_by BIGINT,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uk_ai_taxonomy_version_published
    ON ai_taxonomy_version (status)
    WHERE status = 'published';

-- 6. LLM 幂等 Token 计量与成本台账
CREATE TABLE IF NOT EXISTS ai_llm_usage_event (
    id BIGSERIAL PRIMARY KEY,
    llm_call_id VARCHAR(96) NOT NULL UNIQUE,
    recommendation_id VARCHAR(64),
    execution_id VARCHAR(64),
    scene VARCHAR(32) NOT NULL DEFAULT 'chat',
    stage VARCHAR(32) NOT NULL DEFAULT 'unknown',
    provider VARCHAR(64) NOT NULL DEFAULT '',
    model VARCHAR(96) NOT NULL DEFAULT '',
    prompt_tokens INT,
    completion_tokens INT,
    cached_tokens INT,
    total_tokens INT,
    usage_source VARCHAR(24) NOT NULL DEFAULT 'unavailable',
    latency_ms INT,
    status VARCHAR(24) NOT NULL DEFAULT 'succeeded',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_llm_usage_rec_id
    ON ai_llm_usage_event (recommendation_id, created_at DESC);

-- 7. 推荐合作转化归因表（一笔合作同一归因口径唯一）
CREATE TABLE IF NOT EXISTS ai_cooperation_attribution (
    id BIGSERIAL PRIMARY KEY,
    cooperation_id BIGINT NOT NULL,
    recommendation_id VARCHAR(64) NOT NULL,
    result_type VARCHAR(32) NOT NULL DEFAULT 'achievement',
    result_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    attribution_type VARCHAR(24) NOT NULL DEFAULT 'direct',
    attributed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (cooperation_id, attribution_type)
);

CREATE INDEX IF NOT EXISTS idx_ai_coop_attr_rec_id
    ON ai_cooperation_attribution (recommendation_id);
