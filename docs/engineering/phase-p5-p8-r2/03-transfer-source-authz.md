# 03 — Transfer Source Authorization & Unified Project Creation

- **Migration**: `tech-transfer-service/migrations/pg/058_phase_p5_p8_r2_transfer_authz.sql` (`attribution_channel`, `attribution_verified`, `uq_transfer_project_active_lead`).
- **Source Resolver**: `tech-transfer-service/modules/transfer_ops/source_resolver.py::resolve_and_verify_lead_source()` validates all 4 `sourceType` values (`manual`, `ai_recommendation`, `cooperation_intent`, `bidirectional_match`) inside the DB transaction.
- **Unified Project Creation**: `create_project()` and `convert_lead_to_project()` share `_create_project_in_tx()`, enforcing single-active-project-per-lead idempotency and forbidding parameter overrides on lead conversion.
- **Verification Status**: Unit tests **PASS** (`test_phase_p5_p8_r2_batch_b_transfer_authz.py`); live PG/HTTP tests **BLOCKED** locally (run in CI).
