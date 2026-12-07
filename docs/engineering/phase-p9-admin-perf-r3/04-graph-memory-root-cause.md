# 04. P0-C 知识图谱 DOM 与内存泄漏根因分析

## Profiling 方法与对照实验
使用 [admin-kg-memory-profile.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-kg-memory-profile.mjs) 通过 CDP `Memory.getDOMCounters`、`Performance.getMetrics`、`HeapProfiler.collectGarbage`（双次 GC + 100ms settle）与 `HeapProfiler.takeHeapSnapshot` 进行诊断。

1. **P9-R2 `+302 DOM nodes/cycle` 构成拆解**：
   - `admin-perf-bench.mjs` 原先仅调用一次同步 `HeapProfiler.collectGarbage()` 且无 settle 等待，Blink Oilpan 尚未回收刚卸载页面的约 **292 个已分离节点**，导致读数出现 `+302/cycle` 线性上升。
   - 改为双次 GC + 100ms settle 后（[r3-kg-memory-baseline.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-kg-memory-baseline.json)），页面存活 DOM `liveDomTotal` 在 `0` 轮与 `10` 轮均恒定为 `206`（带 10 行列表数据时恒定为 `396`），`detachedDomCount = 0`。
2. **真实残余泄漏定位（`+10 cdpNodes / cycle` 与 `+3 cdpJsEventListeners / cycle`）**：
   - 对照组（`overview <-> achievements` 切换 5 轮）：`cdpNodes` 恒定 `822 -> 822`（`+0`），`cdpJsEventListeners` 恒定 `196 -> 196`（`+0`）。
   - 禁用 G6 `minimap` 对照：仍为 `+10 cdpNodes/cycle`、`+3 cdpJsEventListeners/cycle`，排除 Minimap。
   - 禁用 G6 `behaviors` 对照：`cdpJsEventListeners` 降为 `194 -> 194`（**`+0`**），证实 `+3 listeners/cycle` 来自 `@antv/g6` v5.1.1 交互行为（`Shortcut` / `BehaviorController`）在销毁链中的事件残留；剩余 `+10 cdpNodes/cycle` 来自 `@antv/g6` / `@antv/g-canvas` 内部容器与离屏画布节点。
