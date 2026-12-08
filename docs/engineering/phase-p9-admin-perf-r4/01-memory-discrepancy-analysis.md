# 01. P0-A 两套知识图谱内存测试差异根因分析

## 对照实验矩阵（[run-memory-discrepancy-matrix.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/profiling/run-memory-discrepancy-matrix.mjs)）

| 实验 | 图谱 | 表格 | 性能监控 | 缩放次数 | 修复前 `nodes/轮` | 修复后 `nodes/轮` | 修复后 `listeners/轮` |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| A | 关闭 | 关闭 | 关闭 | 0 | 0 | **0** | 0 |
| B | 开启 | 关闭 | 关闭 | 0 | 15 | **0** | 3 |
| C | 开启 | 开启 | 关闭 | 0 | 15 | **0** | 3 |
| D | 开启 | 开启 | 开启 | 0 | 15 | **0** | 3 |
| E | 开启 | 开启 | 开启 | 1 | 15 | **0** | 3 |
| F | 开启 | 开启 | 开启 | 2 | 15 | **0** | 3 |
| G | 关闭 | 开启 | 开启 | 0 | 0 | **0** | 0 |

## 302 DOM 节点与 35 监听器的精确来源
通过 `r4-bench-retainer-diff.json` 对比 `admin-perf-bench.mjs --mode memory-kg` 的 0/5 轮快照，直接定位 GC Roots 引用链：
1. **约 292 个 DOM 节点 + 32 个事件监听器/轮**：来自测试脚本调用 `page.waitForSelector('h1:has-text("科技知识图谱")')` 与 `page.waitForSelector('.kg-g6-container canvas')` 返回的 Playwright `ElementHandle`，被 Chromium 固定在 `synthetic:(Global handles)`（`DevTools console`）中，导致整个已卸载的 `KnowledgeGraphView` Vue 组件树（`et`/`tt` VNode 与 `<h1 data-v-bb1896e6="">`）及 `<canvas>` 无法被 GC 回收。
2. **约 10 个 DOM 节点 + 3 个事件监听器/轮**：专项诊断中 `waitForSelector('h1:has-text("成果管理")')` 与 G6 `behaviors`（`Shortcut`/`BehaviorController`）共同贡献。
3. **修复后结果**：将所有脚本的 `waitForSelector(...)` 替换为不持有 `Global handles` 引用的 `page.locator(...).first().waitFor({ state: 'visible' })`（`16d776e`）后，A~G 矩阵与 300 轮压测均实现 **`nodesPerCycle = 0`**（`876 → 876`）。

证据：[r4-memory-discrepancy-matrix.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-memory-discrepancy-matrix.json)、[r4-memory-discrepancy-matrix-after.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-memory-discrepancy-matrix-after.json)。
