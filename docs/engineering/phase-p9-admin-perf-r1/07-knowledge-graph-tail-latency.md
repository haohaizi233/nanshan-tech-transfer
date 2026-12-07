# 07 — 知识图谱增量渲染与长尾性能治理（P1-06）

## 1. 修复位置

- `nanshan-frontend/src/utils/knowledge-graph/graphRenderScheduler.js`（新增）
- `nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js`
- `nanshan-frontend/src/api/knowledgeGraph.js`
- `nanshan-frontend/src/views/admin/KnowledgeGraphView.vue`

## 2. 核心优化

1. **交互状态 O(delta) 差量更新 (`computeInteractionStateDelta`)**：
   - 记录上一次 `selectedNodeId`、`selectedEdgeId`、`highlightNodeSet`、`highlightEdgeSet`、`hasHighlight`。
   - 普通单节点/单边点击时仅更新前一次与当前选中对象（最多 2 个元素），不再全量遍历节点与边；路径高亮开启/关闭时仅更新状态元组发生变化的节点与边。
   - 在 G6 v5 `Graph` 配置中显式定义 `node.state` 与 `edge.state`（`selected`、`active`、`inactive`），完整保留蓝色高亮描边、阴影与非路径节点淡化（`opacity: 0.35`）语义。
2. **串行 Render Scheduler (`createSerialRenderScheduler`)**：
   - 同一 Graph 实例同一时刻仅允许一个拓扑渲染或布局重排事务执行；连续变更时自动合并中间拓扑至最新版本，实例销毁后拒绝后续绘制，非销毁异常通过 `callbacks.onRenderError` 透传。
3. **大图长尾降级与 LOD**：
   - 当 `nodes.length > 150 || edges.length > 400` 时自动关闭入场动画（`animation: false`）、提高力导引衰减率（`alphaDecay: 0.085`）并在渲染后立即应用紧凑标签 LOD。
4. **API 健壮性与 Tab 重试**：
   - `knowledgeGraph.js` 所有读接口统一补齐默认参数 `params = {}` 与 `{ signal } = {}`。
   - `KnowledgeGraphView.vue` 将 `edgesLoaded`/`intelligenceLoaded` 改为 `idle | loading | ready | failed` 状态机，首次失败后切换 Tab 可重新加载。

## 3. 分规模实测数据（`r1-kg-scale.json`）

| 图谱规模 | 点击到视觉反馈 (ms) | 点击到路由提交 (ms) | 点击到可交互 Canvas (ms) |
| --- | --- | --- | --- |
| 80 节点 / 200 边 | 37.75 | 130.67 | 1520.89 |
| 200 节点 / 500 边 | 60.63 | 60.91 | 942.84 |
| 500 节点 / 1500 边 | 43.05 | 43.17 | 2740.38 |
| 1000 节点 / 3000 边 | 48.35 | 48.47 | 5618.74 |

- 常规环境 `knowledge_graph_enter_exit`（24 节点真实默认子图）：P50 **`242.83ms`**（P9 `424.06ms` → 下降 42.7%，且优于基线 `390.71ms`），P95 **`378.45ms`**（P9 `687.77ms` → 下降 45.0%）。
- 弱终端（300ms + 4x CPU）`knowledge_graph_enter_exit` P95：**`2221.53ms`**（P9 `5949.03ms` → 下降 62.7%，且优于基线 `4546.67ms`）。
- 单元测试 `tests/knowledge-graph-perf.test.mjs`：验证 `adaptSubgraphToG6` 1000/3000 规模适配耗时 `< 15ms`、单节点点击 `changedCount === 1/2`、串行调度器并发数为 1 且合并中间任务。
