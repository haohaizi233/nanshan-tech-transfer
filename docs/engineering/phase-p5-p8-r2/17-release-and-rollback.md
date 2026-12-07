# 17 — Release & Rollback Runbook (Phase P5–P8-R2)

## Pre-Deployment Checklist
1. Ensure CI passes on branch `fix/phase-p5-p8-r2-production-closure` (including PostgreSQL + pgvector service tests).
2. Provision isolated `ai_reader_user` (member of `ai_reader_role`) and set `AI_DB_USER`, `AI_DB_PASSWORD`, and `AI_ENFORCE_LEAST_PRIVILEGE=true` in production `.env`.

## Database Migrations (Apply in Order)
- `057_phase_p5_p8_r2_ai_least_privilege_and_views.sql`
- `058_phase_p5_p8_r2_transfer_authz.sql`
- `059_phase_p5_p8_r2_worker_fencing_and_notifications.sql`
- `060_phase_p5_p8_r2_kg_lifecycle.sql`

Verify `schema_gate` reports schema version `060`.

## Rollout Order
1. Apply migrations `057`–`060`.
2. Restart `api`, `ai-agent`, `chat-worker`, `eval-worker`, `embedding-worker`, `match-worker`.
3. Verify `/health/live`, `/health/ready`, `/metrics` (confirm `nanshan_worker_queue_tasks` present), and `ai-agent` startup privilege check logs.

## Rollback Plan
1. Code rollback: redeploy previous release image (`00f6bef7e953b33f49a22399eb2018a3dace814f`).
2. Schema compatibility: migrations `057`–`060` add additive columns/views/indexes (`IF NOT EXISTS` / `CREATE OR REPLACE VIEW`); if rolling back code, keep additive columns and restore `v_ai_public_kg_edge` definition from `057` if needed.
