# 11 — Runtime Deployment & Cross-Process Observability

- **Compose Hardening (`deploy/docker-compose.yml`)**: Enforces `AI_ENFORCE_LEAST_PRIVILEGE: "true"`, `AI_DB_USER`, and `AI_DB_PASSWORD` on `ai-agent`; configures `REDIS_URL` and `redis` health dependency on `embedding-worker` and `match-worker`; configures `json-file` log rotation (`max-size: "20m"`, `max-file: "5"`).
- **Cross-Process Worker Metrics (`core/observability.py`, `app.py`)**: `/metrics` aggregates `bidirectional_match_task` and `ai_embedding_job` status counts from PostgreSQL via `collect_cross_process_worker_metrics()`, emitting `nanshan_worker_queue_tasks{worker="...",status="..."}`.
- **SBOM (`tech-transfer-service/tools/generate_sbom.py`)**: Generates deterministic dependency inventory across all 4 packages.
- **Verification Status**: Unit tests **PASS** (`test_phase_p5_p8_r2_batch_g_observability.py` + `test_production_observability.py`: `6 passed`); live Docker Compose up & HTTP load test **BLOCKED** locally (`docker` not installed on Windows host).
