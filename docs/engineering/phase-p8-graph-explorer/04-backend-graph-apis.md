# 04. 后端图谱 API 契约

在 `tech-transfer-service/routes/knowledge_graph.py` 新增与增强以下接口：

1. `GET /admin/knowledge-graph/entities/{entity_type}/{entity_id}`：返回节点水合详情与各关联实体类型计数。
2. `GET /admin/knowledge-graph/neighbors`：查询指定节点的 1 跳邻居（支持增量画布展开）。
3. `GET /admin/knowledge-graph/stats`：返回已生效边、待审核边及公开成果/需求统计。
4. `POST /admin/knowledge-graph/paths`：支持 `bfs` 与 `dijkstra` 最短关联路径查询，不可达时显式返回 `found=false` 与说明，不虚构连线。
5. `POST /admin/knowledge-graph/ai/analyze`：基于授权子图上下文调用 `nanshan-ai-agent` `/api/ai/graph-analyze`，并执行服务端二次白名单过滤与降级兜底。
6. `GET /admin/knowledge-graph/industry-intelligence`：对 `days` 参数执行真实 SQL 时间窗口过滤（`make_interval`）并在 `disclaimer.period` 如实反映统计周期。

- **OpenAPI 契约检查**：执行 `python tools/export_openapi.py --check` 通过（`pathCount=267`, `schemaCount=74`，同步更新 `docs/api/openapi.json` 与 `nanshan-frontend/src/types/api-generated.d.ts`）。
