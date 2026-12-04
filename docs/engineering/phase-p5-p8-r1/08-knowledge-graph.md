# P5-P8-R1 Batch D：科技知识图谱真实集成与治理（D01–D07）

## 1. 自动构建、实体校验与边治理（D01–D03）

- **自动构建与清理**（`build_knowledge_graph_from_db()`）：从已发布 `achievement`、`demand`、活跃 `institution` 与未终止 `transfer_project` 幂等同步 `belongs_to_org`、`in_technology`、`posted_by_org`、`requires_technology` 与 `matched_in_project` 边及机构规范别名；同时清理已下架/删除内容的失效非人工边。
- **实体校验与防自环**：HTTP 接口调用 `upsert_entity_alias` / `upsert_relation_edge` 时启用 `validate_entities=True`，校验关联成果/需求/机构真实存在并拒绝自环边。
- **边治理与撤销**：新增 `GET /admin/knowledge-graph/edges`、`POST /admin/knowledge-graph/edges/{edge_id}/revoke` 与 `GET /admin/knowledge-graph/entities/search`，所有新增路由已在 `core/rbac_enforcer.py` 声明权限。
- **防环多跳 CTE**：`query_subgraph_db()` 使用 `visited_edges` 数组防环、过滤自环与非 `published` 节点，默认隔离未审核 `ai_suggested` 边。

## 2. AI Agent 图谱增强召回接线（D04）

- 新增 `nanshan-ai-agent/app/services/graph_retrieval.py::query_graph_augmented_recall()`，仅沿 `review_status = 'approved'` 边做有界多跳扩展并按跳数衰减打分。
- 在 `HybridRetrievalEngine.search()` 与 `app/main.py::_search()` 中，当 `strategy.retrieval_engine == 'hybrid_v1'` 且 `strategy.enable_graph_channel == True` 时（默认 `False`），将图谱召回结果水合后送入 `HybridRetrievalEngine` 的硬约束核验与 RRF 融合排序。

## 3. 前端与验收（D05–D07）

- 升级 [KnowledgeGraphView.vue](../../../nanshan-frontend/src/views/admin/KnowledgeGraphView.vue)：提供一键构建同步、实体关键词搜索、子图遍历、AI 建议边审核/撤销以及带领域筛选和口径免责声明的产业供需情报看板。
- 新增真实 PG 集成测试 [test_p8_knowledge_graph_pg.py](../../../tech-transfer-service/tests/test_p8_knowledge_graph_pg.py) 与 AI Agent 单元测试 [test_p8_graph_channel.py](../../../nanshan-ai-agent/tests/test_p8_graph_channel.py)，并纳入 CI 零跳过门禁 `PostgreSQL Knowledge Graph Gate (P5-P8-R1 Batch D)`。
