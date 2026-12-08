# 02. P0-B Heap Snapshot 引用链分析

## 工具实现（[heap-snapshot-reader.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/profiling/heap-snapshot-reader.mjs)）
- 动态读取 V8 快照 `snapshot.meta.node_fields`、`edge_fields`、`node_types`、`edge_types` 与 `detachedness`，不硬编码偏移量；
- 自动分类 `detached_dom`、`event_listener`、`canvas`、`g6_object`、`dom_or_blink`、`vue_runtime`、`closure`；
- 构建强引用反向邻接表（过滤 `weak` 边），BFS 搜索从增长对象到 `(GC roots)` 的最短引用路径。

## 关键引用链证据（[r4-bench-retainer-diff.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-bench-retainer-diff.json) vs [r4-heap-retainer-after.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-heap-retainer-after.json)）
- **修复前（`admin-perf-bench.mjs` 0 → 5 轮）**：
  - `detached_dom`: `688 → 1358`（+670，每轮 +134）
  - `V8EventListener`: `242 → 417`（+175，每轮 +35）
  - 引用链：`(GC roots) -> (Global handles) -> native:<h1 data-v-bb1896e6=""> -> <div data-v-bb1896e6=""> -> <span class="heading-icon">` 与 `(Global handles) -> native:<canvas ...>`。
- **修复后（`r4-heap-retainer-after.json` 0 → 10 轮）**：
  - `nodesPerCycle = 0`（`cdpNodes` 恒定 `822`、`liveDomNodes` 恒定 `404`）。
