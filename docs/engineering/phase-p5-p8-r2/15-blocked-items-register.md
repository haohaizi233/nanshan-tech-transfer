# 15 — Blocked Items Register (Honest Environment Gaps)

Docker Compose runtime boot, fresh `001`–`060` PostgreSQL `pgvector/pgvector:pg16` replay, isolated `LOGIN` `ai_reader_user` privilege verification, and `EXPLAIN (ANALYZE, BUFFERS)` have been **RESOLVED AND VERIFIED (PASS)** on Mac (`mac@192.168.7.197`).

The following items remain honestly marked **BLOCKED** (never fabricated):

1. **External LLM / Embedding Provider Live Credentials**:
   - **Reason**: Real third-party LLM/embedding API credentials are not used in automated smoke containers (dummy LLM env caused `eval-worker` exit code 2 during isolated Compose smoke test).
   - **Mitigation**: Deterministic hash embedding provider and HTTP provider error/timeout tests pass; live model accuracy requires staging/production credentials.
2. **200-Sample AI Retrieval Pool Human Annotation**:
   - **Reason**: `nanshan-ai-agent/evaluation/datasets/v3_p6_200_pool.json` requires domain-expert human review.
   - **Mitigation**: Entries remain honestly marked `pending_human_review`.
3. **Playwright Live Browser E2E Execution**:
   - **Reason**: Live browser E2E requires dedicated seeded multi-org accounts and `E2E_BROWSER_BASE_URL`.
   - **Mitigation**: `nanshan-frontend/e2e/transfer-workbench-r2.spec.js` added and skips gracefully when `E2E_BROWSER_BASE_URL` is unset.
