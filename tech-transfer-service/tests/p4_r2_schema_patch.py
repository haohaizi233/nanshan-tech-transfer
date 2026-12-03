"""Phase P4-R2 安全集成测试 schema 兼容补丁。

PG 集成夹具在独立 schema 中重放 033..039 迁移链，而运行期代码已依赖
047 的 step_up_grant/auth_challenge 请求摘要列，以及 045 的
platform_config_version 表。这里只补这两处必要结构；全部使用
IF NOT EXISTS，保证在夹具中重复调用幂等。
"""

from __future__ import annotations

from typing import Any

R2_SCHEMA_PATCH_SQL = """
DO $$
BEGIN
    IF to_regclass('step_up_grant') IS NOT NULL THEN
        ALTER TABLE step_up_grant
            ADD COLUMN IF NOT EXISTS request_digest VARCHAR(128),
            ADD COLUMN IF NOT EXISTS authorization_version INT;
    END IF;
    IF to_regclass('auth_challenge') IS NOT NULL THEN
        ALTER TABLE auth_challenge
            ADD COLUMN IF NOT EXISTS request_digest VARCHAR(128);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS platform_config_version (
    id BIGSERIAL PRIMARY KEY,
    version_no VARCHAR(32) NOT NULL UNIQUE,
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CONSTRAINT chk_platform_cfg_status CHECK (status IN ('draft', 'published', 'retired')),
    config_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    change_reason VARCHAR(255) NOT NULL DEFAULT '',
    created_by BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    published_by BIGINT NULL REFERENCES app_user(id) ON DELETE SET NULL,
    published_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_platform_config_published
    ON platform_config_version ((status)) WHERE status = 'published';
"""


def apply_r2_schema_patch(cur: Any) -> None:
    """在当前 search_path 的 schema 上补齐 P4-R2 运行期依赖的迁移结构。"""
    cur.execute(R2_SCHEMA_PATCH_SQL)
