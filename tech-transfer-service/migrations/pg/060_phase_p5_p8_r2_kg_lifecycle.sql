-- Phase P5-P8-R2 Batch E: Knowledge graph edge lifecycle, provenance & visibility view update

ALTER TABLE kg_relation_edge
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'inactive', 'stale')),
    ADD COLUMN IF NOT EXISTS source_record_type TEXT,
    ADD COLUMN IF NOT EXISTS source_record_id BIGINT,
    ADD COLUMN IF NOT EXISTS source_version BIGINT NOT NULL DEFAULT 1;

CREATE INDEX IF NOT EXISTS idx_kg_edge_active_src
    ON kg_relation_edge (status, review_status, src_type, src_id);

CREATE INDEX IF NOT EXISTS idx_kg_edge_active_dst
    ON kg_relation_edge (status, review_status, dst_type, dst_id);

-- 更新 AI 只读公开图谱边视图：增加 e.status = 'active' 过滤（保留既有审核与发布过滤）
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
WHERE e.status = 'active'
  AND e.review_status = 'approved'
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

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ai_reader_role') THEN
        GRANT SELECT ON public.v_ai_public_kg_edge TO ai_reader_role;
    END IF;
END $$;
