# 09. 性能基准与 LOD 策略

## 1. 数据适配基准（`nanshan-frontend/tests/knowledge-graph-perf.test.mjs`）

在当前工作区实测 `adaptSubgraphToG6` 四组规模耗时（命令：`node --test tests/knowledge-graph-adapter.test.mjs tests/knowledge-graph-perf.test.mjs`）：

| 规模（节点 / 边） | 实测耗时 (`elapsedMs`) | 结果 |
| --- | --- | --- |
| 80 / 200 | 0.75 ms | PASS |
| 200 / 500 | 1.18 ms | PASS |
| 500 / 1500 | 4.73 ms | PASS |
| 1000 / 3000 | 10.26 ms | PASS |

## 2. 渲染层 LOD（`useGraphRenderer.js`）

- 监听 G6 `aftertransform` 事件，当 `zoom < 0.65 && nodes.length > 30` 时，自动将非中心节点与边标签 `labelOpacity` 设为 `0`，避免高密度缩放时文字重叠；放大后自动恢复。
