# 08. 浏览器性能基准对比报告

测量工具：[admin-perf-bench.mjs](file:///d:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/scripts/admin-perf-bench.mjs)（`vite preview` 生产构建 + Chromium CDP + Mock API）。

## 1. 常规环境（0ms 延迟，1x CPU，20 轮）

| 指标 / 场景 | 优化前 (`baseline.json`) | 优化后 (`after.json`) | 变化 |
| --- | --- | --- | --- |
| 冷加载 (`coldLoadMs`) | 1373.67 ms | 779.83 ms | -43.2% |
| 全程权限 API 请求总数 | 71 | 1 | -98.6% |
| 全程 API 请求总数 | 280 | 68 | -75.7% |
| `overview_to_achievements_and_back` P50 / P95 | 122.98 / 196.12 ms | 91.45 / 138.27 ms | -25.6% / -29.5% |
| `achievements_requirements_institutions_users` P50 / P95 | 124.82 / 182.66 ms | 107.53 / 164.56 ms | -13.9% / -9.9% |
| `achievements_requirements_institutions_users` API/次 (P50 / Mean) | 2 / 3.75 | 0 / 0.2 | -100% / -94.7% |
| `sidebar_toggle_on_table` Layout 次数 (P50 / P95) | 12 / 14 | 8 / 9 | -33.3% / -35.7% |
| `sidebar_toggle_on_table` Layout 耗时 (P50 / P95) | 48.87 / 85.90 ms | 22.25 / 55.02 ms | -54.5% / -35.9% |
| `sidebar_toggle_on_table` LongTask (P95 / Max) | 1 / 2 | 0 / 0 | 清零 |

## 2. 弱网弱终端环境（100ms API 延迟，4x CPU 降速，10 轮）

| 指标 / 场景 | 优化前 (`baseline-throttled.json`) | 优化后 (`after-throttled.json`) | 变化 |
| --- | --- | --- | --- |
| 全程权限 API 请求总数 | 51 | 2 | -96.1% |
| 全程 API 请求总数 | 199 | 57 | -71.4% |
| `achievements_requirements_institutions_users` P50 | 733.00 ms | 266.78 ms | -63.6% |
| `knowledge_graph_enter_exit` P50 | 841.95 ms | 197.72 ms | -76.5% |
| `sidebar_toggle_on_table` Layout 耗时 (P50 / P95) | 133.50 / 210.82 ms | 79.88 / 153.40 ms | -40.2% / -27.2% |
| 结束时 JS Heap | 13.92 MB | 11.86 MB | -14.8% |
