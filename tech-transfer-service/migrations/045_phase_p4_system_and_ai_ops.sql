-- 045_phase_p4_system_and_ai_ops.sql
-- Phase P4：系统管理中心（RBAC/平台配置/维护公告）与 AI 推荐运营中心（策略/词库/反馈/评测样本/实验）
-- 幂等迁移，可安全重复执行。

-- 1. 后台角色定义表
CREATE TABLE IF NOT EXISTS admin_role (
    code          VARCHAR(64) PRIMARY KEY,
    name          VARCHAR(64) NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    is_builtin    BOOLEAN NOT NULL DEFAULT FALSE,
    permissions   JSONB NOT NULL DEFAULT '[]'::jsonb,
    status        VARCHAR(16) NOT NULL DEFAULT 'active'
                  CONSTRAINT chk_admin_role_status CHECK (status IN ('active', 'disabled')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. 后台管理员授权表（复用 app_user，分离普通用户与后台授权）
CREATE TABLE IF NOT EXISTS admin_user_role (
    user_id       BIGINT PRIMARY KEY REFERENCES app_user(id) ON DELETE CASCADE,
    role_code     VARCHAR(64) NOT NULL REFERENCES admin_role(code),
    department    VARCHAR(64) NOT NULL DEFAULT '',
    data_scope    VARCHAR(32) NOT NULL DEFAULT 'all'
                  CONSTRAINT chk_admin_user_scope CHECK (data_scope IN ('all', 'org', 'self')),
    status        VARCHAR(16) NOT NULL DEFAULT 'active'
                  CONSTRAINT chk_admin_user_status CHECK (status IN ('active', 'disabled')),
    grant_reason  VARCHAR(255) NOT NULL DEFAULT '',
    granted_by    BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    granted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_admin_user_role_status ON admin_user_role(status, role_code);

-- 预置 6 个平台角色模板
INSERT INTO admin_role (code, name, description, is_builtin, permissions) VALUES
  ('super_admin', '超级管理员', '拥有系统管理、权限治理、AI 策略发布与全部业务管理权限', TRUE, '["*"]'::jsonb),
  ('platform_operator', '平台运营员', '负责成果、需求、合作对接、资本及机构日常运营', TRUE, '["business.read","business.write","business.review","ai.overview.read","ai.recommendation.read","ai.recommendation.detail","ai.feedback.read","ai.feedback.handle","audit.read"]'::jsonb),
  ('content_auditor', '内容审核员', '负责内容生态治理、敏感词管理与举报复核', TRUE, '["content.read","content.write","content.review","business.read","audit.read"]'::jsonb),
  ('ai_operator', 'AI 运营员', '负责 AI 推荐效果分析、词库维护、实验评测与反馈纠错', TRUE, '["ai.overview.read","ai.recommendation.read","ai.recommendation.detail","ai.diagnostics.read","ai.feedback.read","ai.feedback.handle","ai.strategy.read","ai.strategy.edit","ai.lab.execute","ai.evaluation.execute","ai.model.monitor","ai.cost.read"]'::jsonb),
  ('tech_ops', '技术运维员', '负责系统概况监控、第三方服务连通检测与版本台账查看', TRUE, '["system.overview.read","system.integration.read","system.integration.test","system.version.read","ai.diagnostics.read","ai.model.monitor"]'::jsonb),
  ('auditor', '审计员', '只读查看操作日志、安全状态与系统运行配置', TRUE, '["audit.read","audit.export","system.overview.read","system.version.read","ai.overview.read","ai.recommendation.read"]'::jsonb)
ON CONFLICT (code) DO NOTHING;

-- 历史兼容：将现有 user_role(role_code='admin') 自动回填为 super_admin
INSERT INTO admin_user_role (user_id, role_code, department, data_scope, status, grant_reason)
SELECT ur.user_id, 'super_admin', '平台管理部', 'all', 'active', '历史管理员平滑迁移'
FROM user_role ur
WHERE ur.role_code = 'admin'
ON CONFLICT (user_id) DO NOTHING;

-- 3. 平台业务配置版本表（白名单业务配置，禁止覆盖底层安全参数）
CREATE TABLE IF NOT EXISTS platform_config_version (
    id             BIGSERIAL PRIMARY KEY,
    version_no     VARCHAR(32) NOT NULL UNIQUE,
    status         VARCHAR(24) NOT NULL DEFAULT 'draft'
                   CONSTRAINT chk_platform_cfg_status CHECK (status IN ('draft', 'published', 'retired')),
    config_data    JSONB NOT NULL DEFAULT '{}'::jsonb,
    change_reason  VARCHAR(255) NOT NULL DEFAULT '',
    created_by     BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    published_by   BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    published_at   TIMESTAMPTZ NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_platform_config_published
    ON platform_config_version ((status)) WHERE status = 'published';

INSERT INTO platform_config_version (version_no, status, config_data, change_reason, published_at)
VALUES (
    'cfg-v1.0.0',
    'published',
    '{
      "platformName": "南山科转通",
      "platformIntro": "南山区科技成果转化与产学研合作服务平台",
      "serviceHotline": "",
      "supportEmail": "",
      "serviceHours": "工作日 09:00-18:00",
      "userAgreementVersion": "v1.0",
      "privacyPolicyVersion": "v1.0",
      "cooperationValidDays": 30,
      "maxPendingCooperationPerUser": 10,
      "enableNewUserRegistration": true,
      "enableCapitalService": true,
      "enableAiEvaluation": true
    }'::jsonb,
    '初始化默认业务配置',
    NOW()
)
ON CONFLICT (version_no) DO NOTHING;

-- 4. 系统维护公告表
CREATE TABLE IF NOT EXISTS system_maintenance_notice (
    id            BIGSERIAL PRIMARY KEY,
    title         VARCHAR(160) NOT NULL,
    content       TEXT NOT NULL DEFAULT '',
    scope         VARCHAR(64) NOT NULL DEFAULT 'all',
    status        VARCHAR(24) NOT NULL DEFAULT 'draft'
                  CONSTRAINT chk_maint_notice_status CHECK (status IN ('draft', 'published', 'ended')),
    starts_at     TIMESTAMPTZ NULL,
    ends_at       TIMESTAMPTZ NULL,
    created_by    BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. AI 推荐策略版本表
CREATE TABLE IF NOT EXISTS ai_strategy_version (
    id             BIGSERIAL PRIMARY KEY,
    version_no     VARCHAR(48) NOT NULL UNIQUE,
    name           VARCHAR(120) NOT NULL,
    status         VARCHAR(24) NOT NULL DEFAULT 'draft'
                   CONSTRAINT chk_ai_strategy_status CHECK (status IN ('draft', 'testing', 'pending_review', 'published', 'retired', 'rejected')),
    params         JSONB NOT NULL DEFAULT '{}'::jsonb,
    change_reason  VARCHAR(255) NOT NULL DEFAULT '',
    created_by     BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    published_by   BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    published_at   TIMESTAMPTZ NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_strategy_published
    ON ai_strategy_version ((status)) WHERE status = 'published';

INSERT INTO ai_strategy_version (version_no, name, status, params, change_reason, published_at)
VALUES (
    'v1.0.0-default',
    '默认加权检索与重排基线',
    'published',
    '{
      "titleWeight": 5,
      "bodyWeight": 3,
      "originalTermMultiplier": 2,
      "expandedTermMultiplier": 1,
      "maxExpandedTerms": 4,
      "candidateLimit": 20,
      "defaultTopK": 5,
      "maxTopK": 10,
      "enableLlmRerank": true,
      "fallbackMode": "deterministic_score"
    }'::jsonb,
    '对齐当前 nanshan-ai-agent 检索与重排默认参数',
    NOW()
)
ON CONFLICT (version_no) DO NOTHING;

-- 6. 行业术语词库表
CREATE TABLE IF NOT EXISTS ai_taxonomy_term (
    id              BIGSERIAL PRIMARY KEY,
    standard_term   VARCHAR(120) NOT NULL,
    category        VARCHAR(64) NOT NULL DEFAULT '通用技术',
    relation_type   VARCHAR(24) NOT NULL DEFAULT 'synonym'
                    CONSTRAINT chk_ai_tax_rel CHECK (relation_type IN ('synonym', 'related', 'hypernym', 'hyponym', 'abbr')),
    synonyms        JSONB NOT NULL DEFAULT '[]'::jsonb,
    related_terms   JSONB NOT NULL DEFAULT '[]'::jsonb,
    en_abbr         VARCHAR(64) NOT NULL DEFAULT '',
    en_name         VARCHAR(160) NOT NULL DEFAULT '',
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ai_taxonomy_term UNIQUE (standard_term, category)
);

-- 7. AI 推荐用户反馈与人工复核表
CREATE TABLE IF NOT EXISTS ai_recommendation_feedback (
    id                BIGSERIAL PRIMARY KEY,
    turn_id           VARCHAR(64) NOT NULL,
    user_id           BIGINT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    result_id         VARCHAR(64) NULL,
    feedback_type     VARCHAR(16) NOT NULL
                      CONSTRAINT chk_ai_fb_type CHECK (feedback_type IN ('helpful', 'unhelpful')),
    reason_code       VARCHAR(64) NOT NULL DEFAULT '',
    comment           VARCHAR(500) NOT NULL DEFAULT '',
    status            VARCHAR(24) NOT NULL DEFAULT 'pending'
                      CONSTRAINT chk_ai_fb_status CHECK (status IN ('pending', 'processing', 'resolved', 'rejected')),
    root_cause        VARCHAR(64) NOT NULL DEFAULT '',
    resolution_note   VARCHAR(500) NOT NULL DEFAULT '',
    handled_by        BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    handled_at        TIMESTAMPTZ NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ai_feedback_user_turn UNIQUE (user_id, turn_id)
);

CREATE INDEX IF NOT EXISTS idx_ai_feedback_status ON ai_recommendation_feedback(status, created_at DESC);

-- 8. 评测样本表（脱敏后由人工复核入库）
CREATE TABLE IF NOT EXISTS ai_eval_sample (
    id               BIGSERIAL PRIMARY KEY,
    dataset_version  VARCHAR(32) NOT NULL DEFAULT 'v1',
    query_summary    VARCHAR(500) NOT NULL,
    conditions       JSONB NOT NULL DEFAULT '{}'::jsonb,
    relevant_ids     JSONB NOT NULL DEFAULT '[]'::jsonb,
    irrelevant_ids   JSONB NOT NULL DEFAULT '[]'::jsonb,
    relevance_grade  SMALLINT NOT NULL DEFAULT 2 CHECK (relevance_grade BETWEEN 0 AND 3),
    source_fb_id     BIGINT NULL REFERENCES ai_recommendation_feedback(id) ON DELETE SET NULL,
    created_by       BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. 推荐实验室运行记录表（与普通用户会话/统计完全隔离）
CREATE TABLE IF NOT EXISTS ai_lab_run (
    id                 BIGSERIAL PRIMARY KEY,
    run_type           VARCHAR(24) NOT NULL DEFAULT 'single'
                       CONSTRAINT chk_ai_lab_type CHECK (run_type IN ('single', 'comparison')),
    query_text         VARCHAR(500) NOT NULL,
    scene              VARCHAR(48) NOT NULL DEFAULT 'achievement',
    strategy_a_id      BIGINT NULL REFERENCES ai_strategy_version(id) ON DELETE SET NULL,
    strategy_b_id      BIGINT NULL REFERENCES ai_strategy_version(id) ON DELETE SET NULL,
    result_payload     JSONB NOT NULL DEFAULT '{}'::jsonb,
    latency_ms         NUMERIC(10,1) NULL,
    created_by         BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
