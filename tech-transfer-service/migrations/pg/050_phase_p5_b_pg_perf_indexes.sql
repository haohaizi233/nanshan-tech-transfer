-- P5-B B06: PostgreSQL 高频查询部分/复合索引优化（不修改历史已发布迁移）

DO $$
BEGIN
    IF to_regclass('achievement') IS NOT NULL THEN
        EXECUTE 'CREATE INDEX IF NOT EXISTS idx_achievement_pub_active_updated ON achievement (updated_at DESC, id DESC) WHERE status = ''published'' AND deleted_at IS NULL';
    END IF;
    IF to_regclass('demand') IS NOT NULL THEN
        EXECUTE 'CREATE INDEX IF NOT EXISTS idx_demand_pub_active_updated ON demand (updated_at DESC, id DESC) WHERE status = ''published'' AND deleted_at IS NULL';
    END IF;
    IF to_regclass('cooperation_intent') IS NOT NULL THEN
        EXECUTE 'CREATE INDEX IF NOT EXISTS idx_coop_initiator_status_time ON cooperation_intent (initiator_user_id, status, created_at DESC)';
    END IF;
    IF to_regclass('product_event') IS NOT NULL THEN
        EXECUTE 'CREATE INDEX IF NOT EXISTS idx_product_event_name_actor_time ON product_event (event_name, actor_user_id, created_at DESC)';
    END IF;
END
$$;
