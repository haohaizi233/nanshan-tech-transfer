# 03. 图谱渲染引擎与数据适配器

- **渲染依赖**：`nanshan-frontend/package.json` 引入 `@antv/g6` `v5.1.1`。
- **数据适配（`nanshan-frontend/src/utils/knowledge-graph/graphAdapter.js`）**：
  - 使用 `entityType:entityId` 复合主键避免不同实体类型数字 ID 冲突。
  - 对平行多边自动计算 `curveOffset`，避免多关系重叠。
  - `computeNodeSize` 基于跳数与 PageRank 进行对数平滑（bounding hub node sizes）。
  - `mergeSubgraphs` 支持双击节点增量展开并去重合并。
- **渲染器（`nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js`）**：
  - 支持 `force`（`d3-force`）、`radial`、`dagre` 三种布局切换。
  - 内置 `minimap` 插件、`hover-activate`、`drag-canvas`、`zoom-canvas`、`drag-element` 与右键上下文菜单。
  - 集成缩放 LOD（Level of Detail）：监听 `aftertransform`，当 `zoom < 0.65 && nodes.length > 30` 时隐藏非中心节点与边标签，缩放恢复后自动还原。
