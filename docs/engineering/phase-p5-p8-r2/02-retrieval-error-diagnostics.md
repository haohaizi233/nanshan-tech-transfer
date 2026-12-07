# 02 — Structured Retrieval Error Diagnostics

- **Implementation**: `nanshan-ai-agent/app/services/retrieval_diagnostics.py`
- **Error Taxonomy**: `CHANNEL_DISABLED`, `CHANNEL_UNAVAILABLE`, `PERMISSION_DENIED`, `QUERY_TIMEOUT`, `EMBEDDING_PROVIDER_ERROR`, `VECTOR_DIMENSION_MISMATCH`.
- **Fail-Closed Permission Behavior**: `pgvector_retrieval.py`, `graph_retrieval.py`, `hybrid_retrieval.py`, and `app/main.py::_search()` raise `RetrievalPermissionError` immediately on permission errors instead of returning empty success.
- **Channel Degradation**: Recoverable channel failures record `trace_id` (`current_trace_id()`), `error_code`, and channel status without leaking DB credentials, JWTs, or SQL parameters.
- **Verification Status**: **PASS** (`nanshan-ai-agent` `pytest -q`).
