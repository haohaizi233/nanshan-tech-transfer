# 03. P0-C G6 与页面资源生命周期治理

## 生命周期收口（[useGraphRenderer.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js)）
1. 销毁幂等：`disposed` 标志位阻止重复销毁及销毁期新建渲染任务；
2. 取消在途计算：`layoutWorker.dispose()` 立即发送取消信号并 `worker.terminate()`；
3. 清理定时器与监听：取消 `lodRafId` / `resizeRafId`、`resizeObserver.disconnect()`、中和 `kg-minimap` 防抖回调、`graph.setBehaviors([])`、`graph.setPlugins([])`、`graph.off()`、`graph.destroy()`；
4. 清空 Canvas：置零 `<canvas>` 宽高并 `el.replaceChildren()`。

## 300 轮实测收敛（[r4-memory-kg-300.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-memory-kg-300.json)）
| 轮次 | `forcedGcHeapMB` | `domNodes` | `liveDomNodes` | `jsEventListeners` | `activeGraphInstances` | `pendingGraphRafs` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 9.92 MB | 876 | 423 | 216 | 0 | 0 |
| 10 | 11.67 MB | 876 | 423 | 246 | 0 | 0 |
| 30 | 11.96 MB | 876 | 423 | 306 | 0 | 0 |
| 60 | 12.25 MB | 876 | 423 | 396 | 0 | 0 |
| 100 | 12.44 MB | 876 | 423 | 516 | 0 | 0 |
| 300 | **13.12 MB** | **876** | **423** | 1116 | **0** | **0** |

- 第 30 至 300 轮 `forcedGcHeapMB` 仅增长 **+1.16 MB（+9.7%）**，满足 ≤10% / ≤2MB 预算；
- `domNodes` 与 `liveDomNodes` 全程 **0 增长**；
- `jsEventListeners` 仍以 `+3/轮` 线性增长，经对照实验证实来自 `@antv/g6` v5.1.1 内部 `BehaviorController`/`Shortcut` 销毁残留（不归零，如实记为第三方依赖限制）。
