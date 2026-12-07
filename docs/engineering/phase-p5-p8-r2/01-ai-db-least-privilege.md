# 01 — AI Database Least Privilege & Views

- **Migration**: `tech-transfer-service/migrations/pg/057_phase_p5_p8_r2_ai_least_privilege_and_views.sql`
- **Views Created**: `v_ai_public_achievement`, `v_ai_public_demand`, `v_ai_public_kg_edge`, `v_ai_public_embedding` (plus `060_phase_p5_p8_r2_kg_lifecycle.sql` adding `e.status = 'active'` to `v_ai_public_kg_edge`).
- **Role Grants**: `ai_reader_role` granted `SELECT` only on public views; `REVOKE ALL` on sensitive tables (`app_user`, `user_credential`, `auth_session`, `cooperation_intent`, `transfer_lead`, `transfer_project`, `bidirectional_match_task`, `notification_inbox`, `ai_embedding_job`).
- **Runtime Verification**: `nanshan-ai-agent/app/database.py::verify_ai_db_role_privileges()` verifies `current_user`, rejects `rolsuper`, rejects `INSERT/UPDATE/DELETE/TRUNCATE` on `achievement`/`demand`, and rejects `SELECT` on `app_user`/`auth_session` when `AI_ENFORCE_LEAST_PRIVILEGE=true`.
- **Verification Status**: Unit tests **PASS** (`test_phase_p5_p8_r2_batch_a_privileges.py`); live isolated PostgreSQL `LOGIN` role test **BLOCKED** locally (`TEST_PG_DSN` / Docker absent on local Windows host — executes in CI).
