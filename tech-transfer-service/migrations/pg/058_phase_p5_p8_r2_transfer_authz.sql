-- Phase P5-P8-R2 Batch B (B01-B03): 线索来源可信归因标记与线索单次立项唯一约束

ALTER TABLE transfer_lead
    ADD COLUMN IF NOT EXISTS attribution_channel VARCHAR(32) NOT NULL DEFAULT 'unverified';

ALTER TABLE transfer_lead
    ADD COLUMN IF NOT EXISTS attribution_verified BOOLEAN NOT NULL DEFAULT FALSE;

-- 仅对无推荐/外部来源的纯人工历史线索标记为 verified manual；
-- 历史未核验 recommendation_id 记录保持 unverified，禁止直接记入 AI 业绩。
UPDATE transfer_lead
   SET attribution_channel = 'manual',
       attribution_verified = TRUE
 WHERE source_type = 'manual'
   AND recommendation_id IS NULL
   AND source_id IS NULL
   AND attribution_channel = 'unverified';

-- 一条线索默认仅允许关联一个未终止的转化项目（并发转化幂等保护）
CREATE UNIQUE INDEX IF NOT EXISTS uq_transfer_project_active_lead
    ON transfer_project (lead_id)
    WHERE lead_id IS NOT NULL AND status <> 'terminated';
