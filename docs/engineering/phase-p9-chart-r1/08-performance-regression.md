# 08. 性能回归与构建预算验证（Batch J）

## 1. Vite 生产构建产物体积对比

| 构建产物 | P9 基线 (gzip) | P9-Chart-R1 实测 (gzip) | 状态 |
|---|---:|---:|---|
| 首屏 `index-*.js` | 49.65 kB | 50.30 kB（146.17 kB raw） | PASS（+0.65 kB，无图表库泄露） |
| ECharts `charts-vendor-*.js` | 183.92 kB | 183.92 kB（547.39 kB raw） | PASS（与基线完全一致） |
| G6 `kg-vendor-*.js` | 独立分包 | 405.93 kB（1,414.03 kB raw） | PASS（继续与 ECharts 严格分包） |
| `OverviewView-*.js` | 4.45 kB | 4.49 kB（12.38 kB raw） | PASS |
| `RecommendationOverview-*.js` | 4.38 kB | 6.07 kB（16.43 kB raw） | PASS（含独立状态与 8 项运行态） |

## 2. 路由按需加载与运行期资源样本（Playwright 实测）

- 无图表路由（`/admin/logs`）：`charts-vendor` 请求数为 `0`；
- 图表路由（`/admin/overview` + `/admin/ai/overview`）：`charts-vendor` 仅加载一次；
- 20 次真实 SPA 侧边栏导航切换（`数据概览` ↔ `AI推荐管理`）：
  - 样本数 `n = 20`
  - `P50 = 611 ms`
  - `P95 = 2307 ms`（含首次冷切与 Playwright DOM 断言开销）
  - `Max = 6216 ms`
  - `Failures = 0`
- 内存与实例泄漏检查：
  - `usedJSHeapSize` 采样序列：`[16100000, 16100000, 16100000, 16100000]` bytes（无单调增长）；
  - 离开图表页后：`activeInstances = 0`、`cachedInstances = 0`、`activeObservers = 0`、`totalInits = 41`、`totalDisposes = 41`。
