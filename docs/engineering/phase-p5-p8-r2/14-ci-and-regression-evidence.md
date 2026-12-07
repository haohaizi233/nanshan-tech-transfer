# 14 — CI & Full Regression Evidence (Local Workstation)

All checks below were executed after the final code/test edits on branch `fix/phase-p5-p8-r2-production-closure`:

## 1. `tech-transfer-service`
- `ruff check .` → **PASS** (`All checks passed!`)
- `ruff format --check .` → **PASS** (`409 files already formatted`)
- `python tools/architecture_audit.py --check` → **PASS** (`ARCHITECTURE_AUDIT modules=28 edges=62 cycles=0`)
- `python tools/export_openapi.py --check` → **PASS** (`OPENAPI_CHECK=PASS`, 262 paths, 72 schemas)
- `pytest -q` → **PASS** (`2745 passed, 196 skipped, 1 warning in 64.58s`; skipped tests are live PostgreSQL/Redis integration tests gated on `TEST_PG_DSN` / `REDIS_URL`)

## 2. `nanshan-ai-agent`
- `pytest -q` → **PASS** (`195 passed, 1 skipped, 1 warning, 67 subtests passed in 3.90s`; 1 skipped test is live isolated PG LOGIN role check gated on `TEST_PG_DSN`)
- `python evaluation/runners/run_p6_eval_gate.py` → **PASS** (`P6_EVAL_GATE=PASS`: `totalQueries=9`, `recallAt10=1.0`, `mrr=1.0`, `ndcgAt10=1.0`, `hardConstraintViolationRate=0.0`, `privateLeakCount=0`, `zeroResultAccuracy=1.0`, `groundedEvidenceAccuracy=1.0`)

## 3. `nanshan-frontend`
- `npm run lint` (`eslint src`) → **PASS**
- `npm run build` (`vite build`) → **PASS** (143 modules transformed, built in 904ms)
- `node scripts/check_api_types.mjs` → **PASS** (`API_TYPES_CHECK=PASS interfaces=4`)
- `e2e/transfer-workbench-r2.spec.js` → **BLOCKED** locally (`E2E_BROWSER_BASE_URL` unset)

## 4. `南山小程序/南山`
- `node --test tests/*.test.mjs` → **PASS** (`476 passed, 0 failed`)
- `npm run build:h5` → **PASS** (`DONE Build complete.`)
- `npm run build:mp-weixin` → **PASS** (`DONE Build complete.`)

## 5. Mac Server (`mac@192.168.7.197`) Live PostgreSQL & Docker Compose Verification
- **Native Production Deployment**:
  - Migrations `057`–`060` applied (`actualSchemaVersion = 060`, `v_ai_public_*` views created); `8787/health/live` (`200`), `8787/health/ready` (`200`, `database=ok, schema=ok, redis=ok`), `8001/health` (`200`).
- **Fresh `001`–`060` Replay & Isolated `LOGIN` Role on `pgvector/pgvector:pg16`**:
  - `apply_pg_migrations.py` replayed `001`–`060` cleanly (`actualSchemaVersion = 060`).
  - `ai_reader_user` (`rolsuper=False`): `SELECT` succeeded on `v_ai_public_achievement`, `v_ai_public_demand`, `v_ai_public_kg_edge`, `v_ai_public_embedding`; `InsufficientPrivilege` on `app_user`, `auth_session`, `user_credential`, `INSERT`/`DELETE` on `achievement`.
  - `EXPLAIN (ANALYZE, BUFFERS)`: `v_ai_public_achievement` `0.006 ms`, `v_ai_public_demand` `0.005 ms`, `v_ai_public_kg_edge` `0.067 ms`.
- **Docker Compose Runtime (`nanshan-r2-verify`, isolated ports `18787`/`18001`/`15432`)**:
  - `postgres`, `redis`, `api` (`/health/live`, `/health/ready`, `/metrics`), `ai-agent` (`/health` under `AI_ENFORCE_LEAST_PRIVILEGE=true` + `ai_reader_user`), `chat-worker`, `embedding-worker`, `match-worker` all booted `Up`/`healthy` (note: `eval-worker` restarted with code 2 under dummy LLM env); cleanly torn down (`down -v`).
