# 05. Worker 消息协议与取消机制

实现文件：[graphLayoutProtocol.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/graphLayoutProtocol.js)

- **协议版本**：`LAYOUT_PROTOCOL_VERSION = 1`
- **任务状态**：`queued` | `running` | `cancelled` | `completed` | `failed`
- **主线程 → Worker**：`{ version, type: 'layout' | 'cancel', taskId, graphGeneration, nodes, edges, centerId, layoutType, layoutOptions, maxIterations, deadlineMs, width, height }`（经 `stripReactiveGraphForWorker` 剥离 Vue Proxy/DOM）。
- **Worker → 主线程**：`{ version, taskId, graphGeneration, status, positionsBuffer (Transferable Float32Array), iterations, elapsedMs, convergenceMetrics, error }`。
- **回归测试**：[graph-layout-worker.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/graph-layout-worker.test.mjs) 验证编码解码、任务取消、超时/销毁清理及主线程分片降级（118/118 全部通过）。
