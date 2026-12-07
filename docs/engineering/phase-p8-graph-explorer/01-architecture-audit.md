# 01. 现有项目审计与架构边界

## 调用链审计

1. **前端入口**：`nanshan-frontend/src/views/admin/KnowledgeGraphView.vue`（路由 `/admin/knowledge-graph`），挂载于 `AdminLayout.vue` 与 `AdminSidebar.vue`（图标索引 `9`）。
2. **后端路由与服务**：`tech-transfer-service/routes/knowledge_graph.py` 委托 `tech-transfer-service/modules/knowledge_graph/service.py`，通过 `get_cursor` 访问 PostgreSQL 图谱表与成果/需求/机构/分类表。
3. **AI Agent 服务**：`nanshan-ai-agent/app/main.py` 暴露 `/api/ai/graph-analyze`，通过 `authorize_service_call`（`X-AI-Service-Key`）鉴权，调用 `app/services/graph_rag.py`，复用了既有 `app/llm_client.py`（`chat_completion`、`extract_llm_json`）与 `request_trace` / `get_llm_usages()`。

## 架构健康度检查

- 执行命令：`python tools/architecture_audit.py --check`
- 观测结果：`ARCHITECTURE_AUDIT modules=28 edges=62 cycles=0`（无循环依赖，无 `core -> modules` 逆向依赖）。
