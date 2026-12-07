# 15 — Blocked Items Register (Honest Local Environment Gaps)

The following verification items could not be executed in the local Windows workstation environment and are explicitly recorded as **BLOCKED** (never fabricated):

1. **Docker Compose Live Stack Boot (`docker compose up`)**:
   - **Reason**: `docker` CLI / Docker daemon is not installed on this Windows host.
   - **Mitigation**: `deploy/docker-compose.yml` syntax/env assertions verified by unit test; full container boot must run on Linux CI or Mac target host.
2. **Live PostgreSQL Isolated `LOGIN` Role & `EXPLAIN (ANALYZE, BUFFERS)` Verification**:
   - **Reason**: No live PostgreSQL + pgvector instance is running on localhost (`TEST_PG_DSN` unset).
   - **Mitigation**: SQL, views, and privilege verification logic covered by unit tests and `057`–`060` migrations; live PG execution runs in GitHub Actions PostgreSQL service job.
3. **External LLM / Embedding Provider Live Credentials**:
   - **Reason**: Live third-party LLM/embedding API credentials are not provisioned in local test environment.
   - **Mitigation**: Deterministic hash embedding provider and HTTP provider error/timeout tests pass; live model accuracy requires staging credentials.
4. **200-Sample AI Retrieval Pool Human Annotation**:
   - **Reason**: `nanshan-ai-agent/evaluation/datasets/v3_p6_200_pool.json` requires domain-expert human review.
   - **Mitigation**: Entries remain honestly marked `pending_human_review`.
5. **Playwright Live Browser E2E Execution**:
   - **Reason**: Requires running backend + frontend servers (`E2E_BROWSER_BASE_URL` unset locally).
   - **Mitigation**: `nanshan-frontend/e2e/transfer-workbench-r2.spec.js` added and skips gracefully when `E2E_BROWSER_BASE_URL` is unset.
