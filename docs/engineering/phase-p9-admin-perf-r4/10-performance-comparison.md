# 10. R2 / R3 / R4 同口径性能对比报告

构建基线：`commitSha: 521a46e`，Chromium `159.0.8154.6`，`12th Gen Intel(R) Core(TM) i7-12700K`，`31.77 GB`，`win32 10.0.19045`。

## 1. 三档环境核心指标（`r4-normal` / `r4-latency1000` / `r4-throttled`）
| 场景 / 指标 | `r4-normal` (0ms / 1x, 30轮) | `r4-latency1000` (1000ms / 1x, 30轮) | `r4-throttled` (300ms / 4x, 10轮) | 预算对比 |
| --- | --- | --- | --- | --- |
| 冷启动 `coldLoadMs` | **119.06 ms** | **1,364.84 ms** | **1,040.93 ms** | — |
| `appShellMounts` / `consoleErrors` / `pageErrors` | 1 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 | 0 重挂载 / 0 报错 |
| **浏览器内菜单视觉反馈 P95** (`browserVisualFeedbackMs`) | **37.0 / 32.4 / 32.6 / 31.1 ms** | **32.9 / 32.2 / 33.0 / 31.4 ms** | 62.6 / 55.0 / 126.3 / 54.6 ms | 正常环境 ≤50ms **PASS** |
| **概览 ↔ 成果** (`shellReady` P95 / `dataReady` P95) | **50.54 / 80.92 ms** | **74.81 / 96.47 ms** | **216.59 / 241.60 ms** | 正常≤150 / 4x≤300 **PASS** |
| **高频四列表** (`shellReady` P95 / `dataReady` P95) | **54.55 / 85.26 ms** | **57.61 / 81.44 ms** | **97.50 / 129.67 ms** | 正常≤150 / 4x≤300 **PASS** |
| **AI / 系统 Tab** (`shellReady` P95 / `dataReady` P95) | **59.33 / 79.54 ms** | **61.45 / 95.12 ms** | **176.65 / 197.69 ms** | 正常≤150 / 4x≤300 **PASS** |
| **知识图谱进出** (`dataReady` P50 / P95 / `maxBlock`) | **78.71 / 166.03 ms** (maxBlock **62ms**) | **64.41 / 2,448.74 ms** (maxBlock **67ms**) | **107.32 / 1,597.96 ms** (maxBlock **297ms**) | 4x maxBlock 297ms > 150ms |

## 2. 知识图谱规模压测跨版本对比（`r4-kg-scale.json`）
| 规模（节点 / 边） | R2 耗时 | R3 耗时 | **R4 Worker 耗时** | R4 `shellReadyMs` | R4 预算 | 结论 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 80 / 200 | 21,812.31 ms | 2,331.59 ms | **418.08 ms** | 119.67 ms | ≤1.5s | **PASS**（提速 52x） |
| 200 / 500 | 1,471.79 ms | 2,351.00 ms | **486.95 ms** | 44.25 ms | ≤1.5s | **PASS** |
| 500 / 1500 | 3,719.62 ms | 4,965.66 ms | **1,162.40 ms** | 43.65 ms | ≤3.0s | **PASS** |
| 1000 / 3000 | 7,626.76 ms | 9,401.23 ms | **2,147.11 ms** | **45.22 ms** | ≤5.0s | **PASS**（`shellReady` 提速 189x） |

证据：[r4-normal.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-normal.json)、[r4-latency1000.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-latency1000.json)、[r4-throttled.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-throttled.json)、[r4-kg-scale.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r4/evidence/r4-kg-scale.json)。
