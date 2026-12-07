# 05. 图谱算法与查询优化

1. **Personalized PageRank（`compute_personalized_pagerank`）**：
   - 在 `tech-transfer-service/modules/knowledge_graph/service.py` 中对查询子图计算以焦点节点为偏置的 PageRank，返回节点中心性分数用于前端节点尺寸缩放。
2. **零 N+1 节点水合（`_hydrate_graph_nodes`）**：
   - 按 `entityType` 分组后使用 `WHERE id = ANY(%s)` 批量拉取成果、需求、机构与分类名称、状态与摘要，避免逐节点查询数据库。
3. **有界多跳路径检索（`find_relation_paths`）**：
   - 支持 `bfs`（最少跳数）与 `dijkstra`（按关系来源可信度与置信度加权：`confirmed_fact` 优先于 `ai_suggested`）。
   - 最大跳数限制为 1～3 跳，防止全图爆炸。
