# 16 — Acceptance Matrix (R01–R20)

| Gate | Requirement | Local Status | Evidence / Notes |
| --- | --- | --- | --- |
| R01 | AI DB least-privilege views & grants (`057`, `060`) | PASS (Unit) / BLOCKED (Live PG) | `057`/`060` + `verify_ai_db_role_privileges()` unit-tested; live `LOGIN` role awaits CI PG |
| R02 | Structured retrieval error diagnostics (no silent `pass`) | PASS | `retrieval_diagnostics.py` + `nanshan-ai-agent` `195 passed` |
| R03 | Isolated AI DB role live PostgreSQL verification | BLOCKED | Requires live PG + `TEST_PG_DSN` (unavailable on local Windows host) |
| R04 | Transfer `sourceType` server-side resolution (`TransferSourceResolver`) | PASS | `source_resolver.py` + `test_phase_p5_p8_r2_batch_b_transfer_authz.py` |
| R05 | Verified transfer funnel attribution (no `recommendation_id IS NOT NULL` alone) | PASS | `get_transfer_funnel()` `attributionBreakdown` + unit tests |
| R06 | Unified project creation & single-active-project-per-lead constraint (`058`) | PASS | `_create_project_in_tx()` + `uq_transfer_project_active_lead` |
| R07 | Worker fencing tokens (`execution_version` on claim/complete/fail, `059`) | PASS | `match_worker.py` & `embedding_worker.py` + `test_phase_p5_p8_r2_batch_c_worker_fencing.py` |
| R08 | Atomic idempotency (`ON CONFLICT DO NOTHING`) & Asia/Shanghai notification quota | PASS | `create_or_get_match_task()` & `dispatch_transfer_notification()` |
| R09 | `target_ids` hydration decoupled from keyword filter & `[:10]` cap removed | PASS | `achievement_service.py` & `demand_service.py` + Batch D tests |
| R10 | Independent `pgvector` recall into RRF & strategy flag wiring | PASS | `HybridRetrievalEngine.search()`, `StrategyConfig`, `app/main.py::_search` |
| R11 | Embedding live-entity pruning & stale `content_hash` guard | PASS | `embedding_worker.py` + Batch D tests |
| R12 | Bidirectional match worker structured recall & multi-signal scoring | PASS | `match_worker.py` & `compute_bidirectional_matches()` |
| R13 | AI retrieval evaluation metrics & honest `pending_human_review` pool | PARTIAL | `run_p6_eval_gate.py` `PASS`; 200-sample human annotation `BLOCKED` |
| R14 | Knowledge graph edge lifecycle (`060`), incremental sync & rejected preservation | PASS | `sync_entity_kg_edges()` + `test_phase_p5_p8_r2_batch_e_kg_lifecycle.py` |
| R15 | KG multi-hop visibility & recursion/timeout budgets | PASS | `traverse_graph()`, `query_subgraph_db()`, `graph_retrieval.py` |
| R16 | Scoped `v2` `file_token`, legacy `access_token` telemetry & SSRF hardening | PASS | `core/file_token.py`, `routes/file.py`, `modules/file/service.py` |
| R17 | Docker Compose least-privilege & cross-process `/metrics` | PASS (Unit) / BLOCKED (Runtime) | `deploy/docker-compose.yml` + `nanshan_worker_queue_tasks`; `docker` absent locally |
| R18 | Frontend decomposition (`TransferWorkbenchView.vue`) & typed API contracts | PASS | `TransferFunnelBar.vue`, `TransferLeadModal.vue`, `check_api_types.mjs` |
| R19 | Zero module cycles (`0`), zero `core -> modules`, zero OpenAPI drift | PASS | `architecture_audit.py --check`, `export_openapi.py --check` |
| R20 | Full regression across all 4 packages & R2 acceptance docs (`00`–`17`) | PASS | `2745` backend + `195` AI + `476` miniapp + frontend lint/build |
