# 09 — Knowledge Graph Lifecycle, Multi-Hop Visibility & Budgets

- **Migration**: `tech-transfer-service/migrations/pg/060_phase_p5_p8_r2_kg_lifecycle.sql` (`status`, `source_record_type`, `source_record_id`, `source_version` on `kg_relation_edge`; updated `v_ai_public_kg_edge` to filter `e.status = 'active'`).
- **Incremental Sync**: `modules/knowledge_graph/service.py::sync_entity_kg_edges()` wired into `admin/service.py`, `achievement/service.py`, `demand/service.py`, `transfer_ops/service.py`. Deactivates edges on offline/delete/close/termination, marks stale org/category edges, and never overwrites `review_status = 'rejected'`.
- **Budgets & Visibility**: `traverse_graph()`, `query_subgraph_db()`, and `nanshan-ai-agent/app/services/graph_retrieval.py::query_graph_augmented_recall()` enforce `e.status = 'active'`, `max_hops` (1–3), `max_nodes=80`, `max_edges=200`, `max_neighbors_per_node=25`, cycle prevention, and `SET LOCAL statement_timeout = '1500ms'`.
- **Verification Status**: **PASS** (`test_phase_p5_p8_r2_batch_e_kg_lifecycle.py`, `test_phase_p5_p8_r2_batch_e_graph_budget.py`, `architecture_audit.py --check` `cycles=0`).
