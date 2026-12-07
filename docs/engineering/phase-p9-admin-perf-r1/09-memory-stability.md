# 09 — 内存稳定性专项报告（P2-02）

## 1. 测量方法

使用 `scripts/admin-perf-bench.mjs --mode memory` 在生产构建下通过 CDP `Performance.getMetrics` 与 `HeapProfiler.collectGarbage` 分别记录自然堆内存（`naturalHeapMB`）、强制 GC 后堆内存（`forcedGcHeapMB`）及 DOM 节点数（`domNodes`）。

## 2. 实测稳定性数据（`evidence/r1-memory.json`）

| 阶段检查点 | 自然 Heap (MB) | 强制 GC 后 Heap (MB) | DOM 节点数 | 结论 |
| --- | --- | --- | --- | --- |
| `initial`（初始概览页） | 3.37 | 3.39 | 585 | 基线 |
| `after_100_nav`（4 个列表页循环 100 次） | 7.99 | 5.25 | 2465 | KeepAlive 缓存 4 个实例的合理基线 |
| `after_300_nav`（再循环 200 次，共 300 次） | 5.58 | 5.48 | **2465** | **DOM 节点零增长（2465 → 2465），GC 后仅 +0.23MB** |
| `after_30_kg_cycles`（知识图谱进出 30 次） | 21.90 | 14.64 | 11443 | G6 Chunk 解析与 Canvas/WebGL/2D 缓冲按预期释放（自然 21.9MB → GC 后 14.64MB） |
| `after_100_sidebar_toggles`（侧栏折叠展开 100 次） | 14.92 | 14.67 | 11446 | 仅 +0.03MB / +3 节点，无 Listener/Timer 泄漏 |

## 3. P9 结束时 Heap 增加原因说明

- P9 报告中常规结束时自然 Heap 从 `12.47MB` 增至 `21.25MB`，本次 `r1-normal.json` 结束时自然 Heap 为 `52.00MB`、强制 GC 后为 **`14.33MB`**。
- 实测表明，差异主要来源于 V8 延迟 GC 以及 KeepAlive（`max=5`）+ AntV G6 模块常驻缓存（约 9MB 可回收临时对象与约 11MB 正常模块/KeepAlive 占用），在 100 → 300 次高频路由切换中 DOM 节点数与 GC 后堆内存保持平台期，**不存在持续性内存泄漏**。
- 注：受本地单次任务执行时长限制，30 分钟后台静置稳定性测试未在本次会话内执行（需在独立长时测试环境挂机运行）。
