# 09. P9-R3 统一口径性能对比报告

证据文件（均为 `commitSha: 1f56ef4` 生产构建实测）：
- [r3-normal.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-normal.json)（0ms / 1x CPU，30 轮）
- [r3-latency1000.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-latency1000.json)（1000ms / 1x CPU，30 轮）
- [r3-throttled.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-throttled.json)（300ms / 4x CPU，10 轮）

| 场景 / 指标 | `r3-normal` (0ms / 1x CPU) | `r3-latency1000` (1000ms / 1x CPU) | `r3-throttled` (300ms / 4x CPU) |
| --- | --- | --- | --- |
| 冷启动耗时 `coldLoadMs` | 780.01 ms | 1,613.78 ms | 2,741.70 ms |
| `appShellMounts` / `activeGraphInstances` / `pendingGraphRafs` | 1 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 |
| `consoleErrors` / `pageErrors` / `unmatchedPaths` | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| **概览 ↔ 成果切换** (`visualFeedback` / `dataReady` P50) | 164.21 / 267.45 ms (P95: 369.22 ms) | 105.66 / 178.49 ms (P95: 317.91 ms) | 475.37 / 795.40 ms (P95: 2,789.07 ms) |
| **高频四列表切换** (`visualFeedback` / `dataReady` P50) | 116.82 / 228.59 ms (P95: 317.48 ms) | 71.39 / 125.36 ms (P95: 207.66 ms) | 267.61 / 382.60 ms (P95: 522.85 ms) |
| **AI / 系统 Tab 切换** (`visualFeedback` / `dataReady` P50) | 149.57 / 234.97 ms (P95: 322.52 ms) | 72.00 / 123.20 ms (P95: 176.89 ms) | 274.30 / 370.31 ms (P95: 975.10 ms) |
| **知识图谱进出** (`visualFeedback` / `dataReady` P50 / P95) | 157.06 / 387.62 ms (P95: **863.82 ms**) | 74.10 / 259.65 ms (P95: **2,748.42 ms**) | 207.11 / 969.79 ms (P95: **5,358.98 ms**) |
| **侧边栏折叠** (`durationMs` P50 / P95) | 394.24 / 452.25 ms | 348.67 / 380.17 ms | 617.74 / 664.64 ms |

**关键对比（知识图谱进出 P95）**：
- 常规环境：P9-R2 `6,403.30 ms` → P9-R3 **`863.82 ms`**（**7.4x 提升**）。
- 1000ms 弱网：P9-R2 `9,780.26 ms` → P9-R3 **`2,748.42 ms`**（**3.6x 提升**）。
- 300ms + 4x CPU：P9-R2 `30,794.58 ms` → P9-R3 **`5,358.98 ms`**（**5.7x 提升**）。
