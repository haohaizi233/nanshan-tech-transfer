-- P5-A A02: AI 会话生命周期与推荐运营统计事实解耦
-- 仅持久化最小推荐事实（不含对话原文、模型 Prompt、回复正文或敏感用户资料），
-- 使普通清空聊天记录不再破坏推荐曝光/点击/合作归因漏斗。

CREATE TABLE IF NOT EXISTS ai_recommendation_fact (
    recommendation_id VARCHAR(64) PRIMARY KEY,
    turn_id VARCHAR(64),
    user_id BIGINT,
    scene VARCHAR(32) NOT NULL DEFAULT 'chat',
    strategy_version VARCHAR(64),
    taxonomy_version VARCHAR(64),
    status VARCHAR(24) NOT NULL DEFAULT 'running',
    valid_cards JSONB NOT NULL DEFAULT '[]'::jsonb,
    card_count INTEGER NOT NULL DEFAULT 0,
    attribution_window_days INTEGER NOT NULL DEFAULT 14,
    data_source VARCHAR(32) NOT NULL DEFAULT 'runtime',
    recommended_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMPTZ,
    chat_cleared_at TIMESTAMPTZ,
    anonymized_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ai_rec_fact_user_turn
    ON ai_recommendation_fact (user_id, turn_id);

CREATE INDEX IF NOT EXISTS idx_ai_rec_fact_recommended_at
    ON ai_recommendation_fact (recommended_at DESC);

CREATE INDEX IF NOT EXISTS idx_ai_rec_fact_cohort
    ON ai_recommendation_fact (scene, strategy_version, taxonomy_version, recommended_at DESC);

CREATE INDEX IF NOT EXISTS idx_ai_rec_fact_status_time
    ON ai_recommendation_fact (status, recommended_at DESC);

-- 幂等回填历史 ai_chat_turn 事实（仅提取合法 achievement/demand 卡片引用，不补造曝光/点击）
INSERT INTO ai_recommendation_fact (
    recommendation_id,
    turn_id,
    user_id,
    scene,
    strategy_version,
    taxonomy_version,
    status,
    valid_cards,
    card_count,
    attribution_window_days,
    data_source,
    recommended_at,
    completed_at,
    created_at,
    updated_at
)
SELECT
    t.recommendation_id,
    t.turn_id,
    t.user_id,
    COALESCE(NULLIF(t.scene, ''), 'chat'),
    t.strategy_version,
    t.taxonomy_version,
    t.status,
    COALESCE(
        (
            SELECT jsonb_agg(
                jsonb_build_object('card_type', x.card_type, 'id', x.card_id)
            )
            FROM (
                SELECT DISTINCT
                    card->>'card_type' AS card_type,
                    (card->>'id')::bigint AS card_id
                FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(t.cards) = 'array' THEN t.cards ELSE '[]'::jsonb END
                ) AS card
                WHERE t.status = 'succeeded'
                  AND card->>'card_type' IN ('achievement', 'demand')
                  AND jsonb_typeof(card->'id') = 'number'
                  AND card->>'id' ~ '^[1-9][0-9]*$'
            ) AS x
        ),
        '[]'::jsonb
    ) AS valid_cards,
    COALESCE(
        (
            SELECT COUNT(DISTINCT (card->>'card_type', (card->>'id')::bigint))
            FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(t.cards) = 'array' THEN t.cards ELSE '[]'::jsonb END
            ) AS card
            WHERE t.status = 'succeeded'
              AND card->>'card_type' IN ('achievement', 'demand')
              AND jsonb_typeof(card->'id') = 'number'
              AND card->>'id' ~ '^[1-9][0-9]*$'
        ),
        0
    )::integer AS card_count,
    14,
    'backfill',
    COALESCE(t.created_at, CURRENT_TIMESTAMP),
    t.completed_at,
    COALESCE(t.created_at, CURRENT_TIMESTAMP),
    COALESCE(t.updated_at, t.created_at, CURRENT_TIMESTAMP)
FROM ai_chat_turn t
WHERE t.recommendation_id IS NOT NULL
ON CONFLICT (recommendation_id) DO NOTHING;
