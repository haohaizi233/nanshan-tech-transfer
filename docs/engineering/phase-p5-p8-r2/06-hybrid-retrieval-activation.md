# 06 — Hybrid Retrieval Real Channel Activation

- **Hydration Fix**: `achievement_service.py` and `demand_service.py` no longer truncate `target_ids` to `[:10]` (now deduped up to 100) and skip outer `keyword_sql` `LIKE` filtering when `target_ids is not None`, while keeping all hard constraints (`status = 'published'`, `deleted_at IS NULL`, `exclude_owner_user_id`, price/budget/maturity/region/coop_mode).
- **True Independent Vector Recall**: `HybridRetrievalEngine.search()` accepts `vector_hits` from `pgvector` directly without recomputing doc embeddings online, wires `enable_vector_channel`, `enable_trigram_channel`, `rrf_k`, `rerank_limit`, `score_threshold`, and `DeterministicHashEmbeddingProvider` incorporates `model_version`.
- **Verification Status**: **PASS** (`test_phase_p5_p8_r2_batch_d_hybrid_retrieval.py`, `195 passed, 1 skipped` in `nanshan-ai-agent`).
