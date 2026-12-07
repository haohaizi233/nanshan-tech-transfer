# 07 — Embedding Lifecycle & Bidirectional Match Upgrade

- **Embedding Worker (`modules/ai/embedding_worker.py`)**: Re-queries live entity after computing vectors; deactivates `ai_embedding_record` if entity became non-public/deleted mid-flight and refreshes `content_hash` if modified concurrently.
- **Match Worker (`modules/transfer_ops/match_worker.py` & `service.py::compute_bidirectional_matches`)**: Excludes same-owner records in SQL, enforces price/budget compatibility hard constraints, fuses text overlap + `ai_embedding_record` vector similarity + budget bonus, and emits structured `reasons` and `matchSignals`.
- **Verification Status**: **PASS** (`test_phase_p5_p8_r2_batch_d_match_and_embedding.py`, `test_p7_transfer_ops.py`).
