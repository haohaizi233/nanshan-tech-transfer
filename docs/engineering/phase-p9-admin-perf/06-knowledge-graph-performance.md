# 06. 科技知识图谱渲染性能报告

- **拓扑态与交互态解耦**：
  - [KnowledgeGraphView.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/views/admin/KnowledgeGraphView.vue) 的 `adaptedGraphData` 仅依赖 `subgraph`、`focusNodeId`、`hiddenNodeIds`、`relationFilter`。
  - 节点/边选中及路径高亮通过 `interactionState` 单独传递至 [GraphCanvas.vue](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/components/knowledge-graph/GraphCanvas.vue)，由 [useGraphRenderer.js](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js) 的 `applyInteractionState` 调用 `graph.setElementState(...)` + `graph.draw()` 增量更新，不再重跑 `d3-force` 布局。
- **异步渲染代次与销毁保护**：`useGraphRenderer.js` 引入 `renderGeneration` 计数器，丢弃被新请求或 `destroy()` 抢占的异步渲染；保留 `applyZoomLod()` 缩放降噪与销毁竞态防护。
- **按需 Tab 加载**：挂载时仅加载 `loadStats()` 与 `bootstrapInitialEntity()`，将「关系治理」`loadEdges()` 与「产业供需分析」`loadIntelligence()` 延迟至对应 Tab 首次激活时加载。
- **实测效果**：
  - `knowledge_graph_enter_exit` 单次切换 API 请求数 P50 从 `6`（Max `8`）降至 `2`（Max `4`）。
  - 100ms + 4x CPU 环境下 `knowledge_graph_enter_exit` P50 耗时从 `841.95ms` 降至 `197.72ms`（-76.5%）。
