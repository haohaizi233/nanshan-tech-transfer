# 04. P1-A Web Worker 布局计算卸载架构（`c159ca7`）

## 架构职责分离
- **主线程**（[useGraphRenderer.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js)）：负责 Vue UI、交互事件、坐标缓存查询与 G6 Canvas 绘制。将计算完成的 `(x, y)` 写入节点 `style`，并以 `layout: undefined` 调用 `g.render()`，确保 **G6 不在主线程重复执行力导布局**。
- **Web Worker**（[knowledgeGraphLayout.worker.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/workers/knowledgeGraphLayout.worker.js)）：运行 `d3-force`（3.0.1 ESM），按 16 ticks/批分片迭代并通过 `setTimeout(0)` 让出 Worker 事件循环，使 `cancel` 消息能立即中断长计算；输出采用 `Float32Array` Transferable Buffer 零拷贝回传。
- **Worker 管理与降级**（[useGraphLayoutWorker.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphLayoutWorker.js)）：按需懒创建、latest-request-wins 取消旧任务、`destroy()` 时 `terminate()`；在无 `Worker` 环境自动降级为每次 ≤10ms 的时间分片 `runTimeSlicedForceFallback`。
