# 06. AI Graph RAG 集成（复用现有 AI Agent）

- **核心模块**：`nanshan-ai-agent/app/services/graph_rag.py`
- **服务接口**：`nanshan-ai-agent/app/main.py` 新增 `POST /api/ai/graph-analyze`
- **关键机制**：
  1. **确定性意图识别（`classify_graph_intent`）**：无需额外 LLM 调用即可识别 7 类图谱意图（`GRAPH_PATH_FIND`、`GRAPH_INDUSTRY_ANALYSIS`、`GRAPH_RELATION_SUGGEST`、`GRAPH_MATCH_DISCOVERY`、`GRAPH_ENTITY_SEARCH`、`GRAPH_ENTITY_EXPLAIN`、`GRAPH_RELATION_EXPLORE`）。
  2. **上下文预算裁剪（`compress_graph_context`）**：对节点、边去重并按 `max_nodes=30` / `max_edges=40` 裁剪，触发截断时在 `limitations` 中明确提示。
  3. **抗提示注入与防幻觉白名单（`sanitize_ai_graph_output`）**：System Prompt 明确将节点标题/摘要标为不可信外部业务数据；输出阶段强制校验 `highlightNodeIds`、`highlightEdgeIds`、`paths`、`evidence`、`focusEntities`、`suggestedRelations`，任何不在授权子图内的 ID 一律剔除。
  4. **可观测降级**：当 LLM 未配置、调用异常或 AI Agent 不可达时，显式返回 `degraded=true` 与 `limitations` 说明，并输出基于授权证据的确定性摘要。
