# 05. P0-C 知识图谱资源生命周期收口（`4e332b7`）

## 修复实现（[useGraphRenderer.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js)）
在 `destroy()` 中按以下顺序释放资源：
1. 取消挂起的 `lodRafId` / `resizeRafId` 并归零 `pendingGraphRafs`；
2. 停止渲染调度器并 `resizeObserver.disconnect()`；
3. 调用 `graph.stopLayout?.()`，中和 `kg-minimap` 防抖回调；
4. 在 `graph.destroy()` 前显式调用 `graph.setBehaviors?.([])` 与 `graph.setPlugins?.([])`，触发 `ExtensionController` 在 `context` 尚完整时卸载交互插件；
5. `graph.destroy()` 后将容器内 `<canvas>` 宽高置 0 并调用 `el.replaceChildren()` 释放后备存储。

## 100 轮实测对比（[r3-kg-memory-after.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-kg-memory-after.json)）
| 检查点 | `jsHeapUsedMB` | `liveDomTotal` | `cdpNodes` | `cdpJsEventListeners` | `detachedDomCount` | `activeGraphInstances` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 轮 | 8.44 MB | 396 | 819 | 197 | 0 | 0 |
| 10 轮 | 10.09 MB | 396 | 919 | 227 | — | 0 |
| 100 轮 | **10.46 MB** | **396** | 1819 | 497 | **0** | **0** |

相比 P9-R2 100 轮 `forcedGcHeapMB` 从 `10.88 MB -> 24.76 MB`（+13.88 MB），P9-R3 在 100 轮后 `jsHeapUsedMB` 仅增长 `+2.02 MB`（约 20 KB/轮），`liveDomTotal` 恒定 396，`detachedDomCount = 0`。剩余 `+10 cdpNodes/cycle`、`+3 listeners/cycle` 属于 `@antv/g6` v5.1.1 内部实例残留（已作为第三方依赖限制记录在最终风险说明）。
