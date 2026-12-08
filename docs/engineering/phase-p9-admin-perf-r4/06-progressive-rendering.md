# 06. P1-B 分阶段渲染与有界坐标缓存

1. **有界坐标缓存**（[graphPositionCache.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/graphPositionCache.js)）：
   - LRU 上限 24 条、TTL 5 分钟；
   - 缓存键绑定 `sessionIdentity`、`authzEpoch`、`layoutVersion`、`layoutType`、`centerId` 与拓扑签名 `computeGraphSignature`；
   - 监听 `nanshan-admin-session-changed`、`nanshan-admin-session-cleared` 与 `nanshan-admin-authz-changed` 自动清空。
2. **分阶段遥测**（`window.__NANSHAN_KG_LAST_STAGE__`）：记录 `tier`、`fromCache`、`usedWorker`、`workerElapsedMs`、`layoutReadyMs`、`setDataMs`、`renderAndDrawMs`、`lodMs`、`totalMs`。
3. **1000 节点 Shell Ready 对比**：R3 为 `8,555.22 ms`，R4 卸载至 Worker 后降至 **`45.22 ms`**（导航与页面骨架不再被力导计算阻塞）。
