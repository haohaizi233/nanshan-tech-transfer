-- Phase P4-R2: Step-up 请求摘要与授权版本绑定、词库版本哈希、推荐曝光闭环、LLM 计量索引
-- 严禁修改 001..046 历史迁移，本迁移全部操作幂等且向后兼容存量数据。

-- 1. Step-up 凭证与挑战增加请求内容摘要与授权版本绑定
ALTER TABLE step_up_grant
    ADD COLUMN IF NOT EXISTS request_digest VARCHAR(128),
    ADD COLUMN IF NOT EXISTS authorization_version INT;

ALTER TABLE auth_challenge
    ADD COLUMN IF NOT EXISTS request_digest VARCHAR(128);

-- 2. 行业词库版本增加不可变内容哈希
ALTER TABLE ai_taxonomy_version
    ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64);

-- 3. LLM 用量事件增加请求关联与错误分类及聚合索引
ALTER TABLE ai_llm_usage_event
    ADD COLUMN IF NOT EXISTS request_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS error_category VARCHAR(64);

CREATE INDEX IF NOT EXISTS idx_ai_llm_usage_created_stage
    ON ai_llm_usage_event (created_at DESC, stage);

-- 4. 真实推荐卡片曝光表（前端可视区曝光幂等落库）
CREATE TABLE IF NOT EXISTS ai_recommendation_impression (
    id BIGSERIAL PRIMARY KEY,
    recommendation_id VARCHAR(64) NOT NULL,
    user_id BIGINT NOT NULL,
    target_type VARCHAR(32) NOT NULL,
    target_id BIGINT NOT NULL,
    position INT NOT NULL DEFAULT 1,
    scene VARCHAR(32) NOT NULL DEFAULT 'chat',
    client_source VARCHAR(24) NOT NULL DEFAULT 'h5',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (recommendation_id, user_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_ai_rec_impression_rec_user
    ON ai_recommendation_impression (recommendation_id, user_id);

-- 5. 推荐记录与用户组合索引
CREATE INDEX IF NOT EXISTS idx_ai_chat_turn_rec_user
    ON ai_chat_turn (recommendation_id, user_id)
    WHERE recommendation_id IS NOT NULL;
