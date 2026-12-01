-- 算法备案：内容生态治理（关键词过滤 / 自动审核记录 / 举报与人工复核）
-- 与 audit_log（操作审计）、product_event（业务埋点）严格隔离：本文件只存治理业务数据。
BEGIN;

-- 关键词库：管理员在后台维护，自动审核实时读取启用中的词条
CREATE TABLE IF NOT EXISTS public.content_sensitive_word (
    id BIGSERIAL PRIMARY KEY,
    word VARCHAR(128) NOT NULL,
    category VARCHAR(32) NOT NULL DEFAULT 'other',
    level VARCHAR(16) NOT NULL DEFAULT 'REVIEW' CHECK (level IN ('BLOCK', 'REVIEW')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_by_user_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_content_sensitive_word_word
    ON public.content_sensitive_word (lower(word));
CREATE INDEX IF NOT EXISTS idx_content_sensitive_word_enabled
    ON public.content_sensitive_word (enabled, category);

-- 自动审核记录：每一次关键词过滤留痕，供算法备案「自动审核」举证
CREATE TABLE IF NOT EXISTS public.content_moderation_record (
    id BIGSERIAL PRIMARY KEY,
    target_type VARCHAR(32) NOT NULL,
    target_id BIGINT,
    submitter_user_id BIGINT,
    source VARCHAR(32) NOT NULL DEFAULT 'content_submit',
    stage VARCHAR(32) NOT NULL DEFAULT 'auto_keyword',
    decision VARCHAR(16) NOT NULL CHECK (decision IN ('PASS', 'REVIEW', 'BLOCK')),
    matched_words JSONB NOT NULL DEFAULT '[]'::jsonb,
    matched_count INTEGER NOT NULL DEFAULT 0,
    engine_version VARCHAR(32) NOT NULL,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    request_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_content_moderation_created_at
    ON public.content_moderation_record (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_content_moderation_target
    ON public.content_moderation_record (target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_content_moderation_decision
    ON public.content_moderation_record (decision, created_at DESC);

-- 举报单：用户入口提交，管理员人工复核处置
CREATE TABLE IF NOT EXISTS public.content_report (
    id BIGSERIAL PRIMARY KEY,
    target_type VARCHAR(32) NOT NULL,
    target_id BIGINT NOT NULL,
    reporter_user_id BIGINT NOT NULL,
    reason VARCHAR(32) NOT NULL,
    detail VARCHAR(1000),
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'ACCEPTED', 'REJECTED')),
    handler_user_id BIGINT,
    handle_note VARCHAR(1000),
    handled_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_content_report_status_created_at
    ON public.content_report (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_content_report_target
    ON public.content_report (target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_content_report_reporter
    ON public.content_report (reporter_user_id, created_at DESC);

-- 基础词库（可后台增删改）：仅收录明确的违法违规/垃圾信息类别，避免误伤正常科技成果描述
INSERT INTO public.content_sensitive_word (word, category, level, enabled) VALUES
    ('赌博', 'illegal', 'BLOCK', TRUE),
    ('博彩', 'illegal', 'BLOCK', TRUE),
    ('诈骗', 'illegal', 'BLOCK', TRUE),
    ('色情', 'illegal', 'BLOCK', TRUE),
    ('代开发票', 'illegal', 'BLOCK', TRUE),
    ('刷单返利', 'fraud', 'BLOCK', TRUE),
    ('虚假宣传', 'misleading', 'REVIEW', TRUE),
    ('违禁药品', 'illegal', 'REVIEW', TRUE)
ON CONFLICT (lower(word)) DO NOTHING;

COMMIT;
