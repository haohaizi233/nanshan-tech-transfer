# 00. 范围与交付基线（Phase P8-UI-AI）

- **目标**：在现有南山科转通平台（`nanshan-frontend` / `tech-transfer-service` / `nanshan-ai-agent`）内构建 AI 驱动的科技知识图谱探索工作台，替代原有文本列表展示，并打通 Graph RAG、路径分析、关系治理与业务转化链路。
- **基线 Commit**：`39f64b2`（`main`）
- **开发分支**：`feat/phase-p8-graph-explorer`
- **分批提交记录**：
  - Batch A (`44f75ba`): `@antv/g6` v5.1.1、后端实体详情/邻居/统计/PageRank/零 N+1 水合、前端图谱基础组件与适配器
  - Batch B (`4ceff4d`): `find_relation_paths`（BFS/Dijkstra）、`GraphCanvas.vue`、`GraphPathPanel.vue`、`KnowledgeGraphView.vue` 重构及适配器单测
  - Batch C (`7ec9b67`): `nanshan-ai-agent/app/services/graph_rag.py`、`/api/ai/graph-analyze`、`/admin/knowledge-graph/ai/analyze`、`GraphAiAssistant.vue` 与单测
  - Batch D (`cc3645d`): `GraphEntityPanel.vue` 与 `KnowledgeGraphView.vue` 业务联动（成果/需求/机构跳转、双向匹配、转化线索创建）
  - Batch E (`900e508`): `useGraphRenderer.js` 缩放 LOD 与 `knowledge-graph-perf.test.mjs` 性能基准
  - Batch F: `knowledge-graph-explorer.spec.js`、全量回归验证与 14 份工程交付文档
