"""Phase P5-P8-R2 Batch E tests: KG incremental sync, rejected-edge preservation & traversal budgets."""

from __future__ import annotations

from modules.knowledge_graph.service import sync_entity_kg_edges, traverse_graph


class _FakeKgCur:
    def __init__(self, *, entity_row: dict | None, existing_edges: list[dict] | None = None):
        self._sql = ""
        self.executed: list[tuple[str, tuple]] = []
        self._entity_row = entity_row
        self._existing_edges = existing_edges or []
        self.rowcount = 1

    def execute(self, sql, params=()):
        self._sql = sql
        self.executed.append((sql, tuple(params)))

    def fetchone(self):
        if "SELECT to_regclass" in self._sql:
            return {"rel": "kg_relation_edge"}
        if "information_schema.columns" in self._sql:
            return {"1": 1}
        if "FROM achievement WHERE id" in self._sql or "FROM demand WHERE id" in self._sql:
            return self._entity_row
        return None

    def fetchall(self):
        if "FROM kg_relation_edge" in self._sql:
            return self._existing_edges
        return []


def test_e01_sync_entity_kg_edges_deactivates_on_offline_and_preserves_rejected():
    offline_cur = _FakeKgCur(
        entity_row={"id": 10, "org_id": 2, "category_id": 3, "status": "offline", "deleted_at": None, "version": 4}
    )
    res_off = sync_entity_kg_edges(offline_cur, "achievement", 10)
    assert res_off["deactivated"] == 1
    assert any("SET status = 'inactive'" in sql for sql, _ in offline_cur.executed)

    pub_cur = _FakeKgCur(
        entity_row={"id": 10, "org_id": 2, "category_id": 3, "status": "published", "deleted_at": None, "version": 5},
        existing_edges=[
            {"id": 99, "relation_type": "belongs_to_org", "dst_type": "institution", "dst_id": 999},
        ],
    )
    res_pub = sync_entity_kg_edges(pub_cur, "achievement", 10)
    assert res_pub["staled"] == 1
    assert res_pub["upserted"] == 2
    assert any("SET status = 'stale'" in sql for sql, _ in pub_cur.executed)
    upsert_sqls = [sql for sql, _ in pub_cur.executed if "INSERT INTO kg_relation_edge" in sql]
    assert upsert_sqls
    # Rejected edges must never be auto-restored to approved
    assert all("WHEN kg_relation_edge.review_status = 'rejected' THEN 'rejected'" in s for s in upsert_sqls)


def test_e02_traverse_graph_enforces_active_status_visibility_and_budgets():
    edges = [
        # Active approved hop-1
        {
            "src_type": "achievement",
            "src_id": 1,
            "relation_type": "belongs_to_org",
            "dst_type": "institution",
            "dst_id": 10,
            "review_status": "approved",
            "status": "active",
        },
        # Inactive edge (must be ignored)
        {
            "src_type": "achievement",
            "src_id": 1,
            "relation_type": "in_technology",
            "dst_type": "technology",
            "dst_id": 20,
            "review_status": "approved",
            "status": "inactive",
        },
        # Disallowed private node (must be filtered by allowed_nodes)
        {
            "src_type": "institution",
            "src_id": 10,
            "relation_type": "belongs_to_org",
            "dst_type": "achievement",
            "dst_id": 999,
            "review_status": "approved",
            "status": "active",
        },
        # Cycle edge back to start
        {
            "src_type": "institution",
            "src_id": 10,
            "relation_type": "belongs_to_org",
            "dst_type": "achievement",
            "dst_id": 1,
            "review_status": "approved",
            "status": "active",
        },
    ]
    # Add 10 valid hop-2 neighbors to test max_neighbors_per_node budget
    for idx in range(200, 210):
        edges.append(
            {
                "src_type": "institution",
                "src_id": 10,
                "relation_type": "belongs_to_org",
                "dst_type": "achievement",
                "dst_id": idx,
                "review_status": "approved",
                "status": "active",
            }
        )
    allowed = {("achievement", 1), ("institution", 10), ("technology", 20)} | {
        ("achievement", idx) for idx in range(200, 210)
    }

    sub = traverse_graph(
        edges,
        ("achievement", 1),
        max_hops=2,
        allowed_nodes=allowed,
        max_neighbors_per_node=3,
        max_nodes=10,
        max_edges=10,
    )
    node_keys = {(n["entityType"], n["entityId"]) for n in sub["nodes"]}
    assert ("technology", 20) not in node_keys  # inactive filtered
    assert ("achievement", 999) not in node_keys  # disallowed filtered
    assert sub["truncated"] is True
    assert sub["budget"]["maxNeighborsPerNode"] == 3
