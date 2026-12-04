-- P5-A A05: 数据库最小权限角色体系与 AI 只读权限边界
-- 禁止在脚本中硬编码密码；所有角色均以 NOLOGIN 权限组创建，实际登录账号通过 GRANT <role> TO <user> 继承。

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'migration_role') THEN
        CREATE ROLE migration_role NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'application_role') THEN
        CREATE ROLE application_role NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ai_reader_role') THEN
        CREATE ROLE ai_reader_role NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'monitoring_role') THEN
        CREATE ROLE monitoring_role NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'backup_role') THEN
        CREATE ROLE backup_role NOLOGIN;
    END IF;
END
$$;

-- 严格禁止 AI 只读角色创建对象、执行 DDL 或读取认证凭据/验证码/敏感个人资料
REVOKE CREATE ON SCHEMA public FROM ai_reader_role;
REVOKE ALL ON SCHEMA public FROM ai_reader_role;
GRANT USAGE ON SCHEMA public TO ai_reader_role;

DO $$
DECLARE
    sensitive_tbl text;
    readable_tbl text;
BEGIN
    FOREACH sensitive_tbl IN ARRAY ARRAY[
        'app_user',
        'user_credential',
        'user_profile',
        'auth_session',
        'auth_challenge',
        'recovery_grant',
        'step_up_grant',
        'sms_delivery_task',
        'email_delivery_task',
        'audit_log',
        'schema_migrations'
    ]
    LOOP
        IF to_regclass(sensitive_tbl) IS NOT NULL THEN
            EXECUTE format('REVOKE ALL ON TABLE %I FROM ai_reader_role', sensitive_tbl);
        END IF;
    END LOOP;

    FOREACH readable_tbl IN ARRAY ARRAY[
        'achievement',
        'demand',
        'institution',
        'inventor',
        'achievement_inventor',
        'achievement_media',
        'demand_attachment',
        'ai_recommendation_strategy',
        'ai_taxonomy_version',
        'ai_taxonomy_term'
    ]
    LOOP
        IF to_regclass(readable_tbl) IS NOT NULL THEN
            EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLE %I FROM ai_reader_role', readable_tbl);
            EXECUTE format('GRANT SELECT ON TABLE %I TO ai_reader_role', readable_tbl);
        END IF;
    END LOOP;
END
$$;

-- 监控角色只读系统指标视图
GRANT USAGE ON SCHEMA public TO monitoring_role;
