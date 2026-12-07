-- Phase P5-P8-R2 Batch A (A01): AI 只读角色最小权限与安全检索视图

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ai_reader_role') THEN
        CREATE ROLE ai_reader_role NOLOGIN;
    END IF;
END
$$;

-- 1. 公开成果只读安全视图（屏蔽联系方式、驳回原因、删除/草稿态记录）
CREATE OR REPLACE VIEW public.v_ai_public_achievement AS
SELECT
    a.id,
    a.org_id,
    a.source_org_name,
    a.title,
    a.category_id,
    a.tech_intro,
    a.tech_route,
    a.maturity_level,
    a.maturity_desc,
    a.application_fields,
    a.innovation_points,
    a.pricing_mode,
    a.price_min_wan,
    a.price_max_wan,
    a.status,
    a.version,
    a.published_at,
    a.created_at,
    a.updated_at
FROM public.achievement a
WHERE a.status = 'published'
  AND a.deleted_at IS NULL;

-- 2. 公开需求只读安全视图（屏蔽联系方式、驳回原因、草稿/关闭/已删除记录）
CREATE OR REPLACE VIEW public.v_ai_public_demand AS
SELECT
    d.id,
    d.org_id,
    d.title,
    d.category_id,
    d.description,
    d.region,
    d.coop_mode,
    d.budget_min_wan,
    d.budget_max_wan,
    d.budget_negotiable,
    d.expect_deadline,
    d.deadline_desc,
    d.status,
    d.version,
    d.published_at,
    d.created_at,
    d.updated_at
FROM public.demand d
WHERE d.status = 'published'
  AND d.deleted_at IS NULL;

-- 3. 已审核公开知识图谱边视图（双端节点均必须可见，过滤自环与未审核边）
CREATE OR REPLACE VIEW public.v_ai_public_kg_edge AS
SELECT
    e.id,
    e.src_type,
    e.src_id,
    e.relation_type,
    e.dst_type,
    e.dst_id,
    e.relation_source,
    e.confidence,
    e.review_status,
    e.evidence_note,
    e.created_at,
    e.updated_at
FROM public.kg_relation_edge e
WHERE e.review_status = 'approved'
  AND NOT (e.src_type = e.dst_type AND e.src_id = e.dst_id)
  AND (
      CASE e.src_type
          WHEN 'achievement' THEN EXISTS (
              SELECT 1 FROM public.achievement a
               WHERE a.id = e.src_id AND a.status = 'published' AND a.deleted_at IS NULL
          )
          WHEN 'demand' THEN EXISTS (
              SELECT 1 FROM public.demand d
               WHERE d.id = e.src_id AND d.status = 'published' AND d.deleted_at IS NULL
          )
          WHEN 'institution' THEN EXISTS (
              SELECT 1 FROM public.institution i
               WHERE i.id = e.src_id AND i.deleted_at IS NULL
          )
          ELSE TRUE
      END
  )
  AND (
      CASE e.dst_type
          WHEN 'achievement' THEN EXISTS (
              SELECT 1 FROM public.achievement a
               WHERE a.id = e.dst_id AND a.status = 'published' AND a.deleted_at IS NULL
          )
          WHEN 'demand' THEN EXISTS (
              SELECT 1 FROM public.demand d
               WHERE d.id = e.dst_id AND d.status = 'published' AND d.deleted_at IS NULL
          )
          WHEN 'institution' THEN EXISTS (
              SELECT 1 FROM public.institution i
               WHERE i.id = e.dst_id AND i.deleted_at IS NULL
          )
          ELSE TRUE
      END
  );

-- 4. 公开语义向量索引视图（兼容未安装 pgvector 扩展的环境）
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = 'public'
           AND table_name = 'ai_embedding_record'
           AND column_name = 'embedding_vec'
    ) THEN
        EXECUTE $v$
            CREATE OR REPLACE VIEW public.v_ai_public_embedding AS
            SELECT
                r.id,
                r.entity_type,
                r.entity_id,
                r.content_hash,
                r.model_version,
                r.dims,
                r.embedding_json,
                r.embedding_vec,
                r.status,
                r.updated_at
            FROM public.ai_embedding_record r
            WHERE r.status = 'ready'
              AND (
                  (r.entity_type = 'achievement' AND EXISTS (
                      SELECT 1 FROM public.achievement a
                       WHERE a.id = r.entity_id AND a.status = 'published' AND a.deleted_at IS NULL
                  ))
                  OR
                  (r.entity_type = 'demand' AND EXISTS (
                      SELECT 1 FROM public.demand d
                       WHERE d.id = r.entity_id AND d.status = 'published' AND d.deleted_at IS NULL
                  ))
              )
        $v$;
    ELSE
        EXECUTE $v$
            CREATE OR REPLACE VIEW public.v_ai_public_embedding AS
            SELECT
                r.id,
                r.entity_type,
                r.entity_id,
                r.content_hash,
                r.model_version,
                r.dims,
                r.embedding_json,
                r.status,
                r.updated_at
            FROM public.ai_embedding_record r
            WHERE r.status = 'ready'
              AND (
                  (r.entity_type = 'achievement' AND EXISTS (
                      SELECT 1 FROM public.achievement a
                       WHERE a.id = r.entity_id AND a.status = 'published' AND a.deleted_at IS NULL
                  ))
                  OR
                  (r.entity_type = 'demand' AND EXISTS (
                      SELECT 1 FROM public.demand d
                       WHERE d.id = r.entity_id AND d.status = 'published' AND d.deleted_at IS NULL
                  ))
              )
        $v$;
    END IF;
END
$$;

-- 5. 最小权限矩阵：严禁访问敏感/私密业务表，仅授予必要只读视图与公开检索支撑表
DO $$
DECLARE
    tbl text;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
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
        'schema_migrations',
        'cooperation_intent',
        'transfer_lead',
        'transfer_lead_followup',
        'transfer_project',
        'transfer_milestone',
        'bidirectional_match_task',
        'notification_inbox',
        'notification_preference',
        'ai_embedding_job',
        'ai_recommendation_fact',
        'ai_chat_turn',
        'ai_chat_run'
    ]
    LOOP
        IF to_regclass(tbl) IS NOT NULL THEN
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM ai_reader_role', tbl);
        END IF;
    END LOOP;

    FOREACH tbl IN ARRAY ARRAY[
        'v_ai_public_achievement',
        'v_ai_public_demand',
        'v_ai_public_kg_edge',
        'v_ai_public_embedding',
        'ai_embedding_record',
        'kg_relation_edge',
        'kg_entity_alias',
        'organization',
        'achievement_category',
        'demand_category'
    ]
    LOOP
        IF to_regclass(tbl) IS NOT NULL THEN
            EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLE public.%I FROM ai_reader_role', tbl);
            EXECUTE format('GRANT SELECT ON TABLE public.%I TO ai_reader_role', tbl);
        END IF;
    END LOOP;
END
$$;
