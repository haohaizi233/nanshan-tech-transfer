# 08. 统一性能测试体系与环境绑定（`1f56ef4`）

[admin-perf-bench.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-perf-bench.mjs) 在 P9-R3 升级：
1. **构建与环境绑定**：每份 JSON 强制输出 `commitSha`、`browserVersion`、`operatingSystem`、`cpuModel`、`totalMemGB`、`nodeVersion`。
   - 当前产品代码构建基线：`commitSha: 1f56ef4`，`Chromium 159.0.8154.6`，`win32 10.0.19045 (x64)`，`12th Gen Intel(R) Core(TM) i7-12700K`，`31.77 GB`，`Node v26.13.0`。
2. **双次 GC + DOM/监听器采样**：`getHeapSnapshot()` 执行两次 `HeapProfiler.collectGarbage()` 并间隔 100ms，同时记录 `Memory.getDOMCounters` 的 `domNodes` 与 `jsEventListeners`。
3. **Graph Interactive Ready**：在知识图谱场景中等待 `graphRenders` 递增且 Canvas 尺寸就绪后，真实点击放大控件 `.kg-zoom-dock button[title="放大"]`。
4. **未执行/不可比说明**：历史旧版本（P9 优化前 / P9 / P9-R1）未在当前同机同 Chromium 环境下重跑（标记为 `NOT_RE-RUN_ON_R3_HARNESS`），因此下文重点对比同口径下的 P9-R2 与 P9-R3 实测数据，不跨口径拼接百分比。
