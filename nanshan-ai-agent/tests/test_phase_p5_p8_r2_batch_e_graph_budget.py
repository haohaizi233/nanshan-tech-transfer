"""Phase P5-P8-R2 Batch E tests: AI agent graph_retrieval budgets & active edge filtering."""

from __future__ import annotations

from app.services.graph_retrieval import query_graph_augmented_recall


class _FakeGraphCur:
    def __init__(self, *, has_view: bool):
        self._has_view = has_view
        self.executed: list[tuple[str, tuple]] = []
        self._last_sql = ""

    def execute(self, sql, params=()):
        self._last_sql = sql
        self.executed.append((sql, tuple(params)))

    def fetchone(self):
        if "to_regclass" in self._last_sql:
            return {"vrel": "v_ai_public_kg_edge" if self._has_view else None, "trel": "kg_relation_edge"}
        return None

    def fetchall(self):
        return [{"entity_id": 55, "min_hop": 2, "path_count": 1}]


def test_e03_graph_retrieval_sets_timeout_and_edge_budget():
    cur_view = _FakeGraphCur(has_view=True)
    rows, used = query_graph_augmented_recall(
        cur_view,
        entity_type="achievement",
        seed_ids=[1],
        max_hops=5,  # clamped to 3
        limit=10,
        max_edges=120,
        max_neighbors_per_node=15,
        statement_timeout_ms=1200,
    )
    assert used is True
    assert rows[0]["entityId"] == 55
    assert any("SET LOCAL statement_timeout = '1200ms'" in sql for sql, _ in cur_view.executed)
    cte_sql, cte_params = next((s, p) for s, p in cur_view.executed if "WITH RECURSIVE" in s)
    assert "v_ai_public_kg_edge" in cte_sql
    assert "cardinality(g.visited_edges) < %s" in cte_sql
    assert cte_params[2] == 3  # max_hops clamped
    assert cte_params[3] == 120  # edge_budget

    cur_tbl = _FakeGraphCur(has_view=False)
    query_graph_augmented_recall(cur_tbl, entity_type="achievement", seed_ids=[1])
    tbl_sql, _ = next((s, p) for s, p in cur_tbl.executed if "WITH RECURSIVE" in s)
    assert "e.status = 'active'" in tbl_sql
