# 08. 性能对比与分包隔离报告（Batch I）

## 1. Vite 构建产物前后对比（`nanshan-frontend`）
| 产物 / 指标 | 改造前基线 | 改造后 | 变化说明 |
|---|---|---|---|
| 首屏入口 JS (`index-*.js`) | `144.11 kB` (gzip `49.54 kB`) | `144.36 kB` (gzip `49.65 kB`) | 仅 `+0.11 kB` gzip，ECharts 未进入首屏 |
| 首屏入口 CSS (`index-*.css`) | `33.87 kB` (gzip `7.91 kB`) | `33.87 kB` (gzip `7.91 kB`) | 零增长 |
| 后台首页 (`OverviewView-*.js`) | `14.80 kB` (gzip `4.97 kB`) | `12.31 kB` (gzip `4.45 kB`) | 移除手写 SVG 样条计算，页面体积下降 |
| 推荐概览 (`RecommendationOverview-*.js`) | `8.16 kB` (gzip `3.39 kB`) | `10.95 kB` (gzip `4.38 kB`) | 含漏斗与双通道状态适配 |
| 图表异步分包 (`charts-vendor-*.js`) | 无 | `547.39 kB` (gzip `183.92 kB`) | 独立异步 chunk，仅图表页按需加载 |
| 知识图谱分包 (`kg-vendor-*.js`) | 随 `KnowledgeGraphView` (`422.91 kB` gzip) | `1,414.03 kB` (gzip `405.93 kB`) | 与 `charts-vendor` 完全隔离 |

## 2. Manifest 路由分包隔离验证
通过解析 `dist/.vite/manifest.json` 的导入依赖图验证：
- `index.html`、`LogView.vue`、`UserView.vue`、`AchievementView.vue`、`KnowledgeGraphView.vue` 等 **20 个非统计图表入口全部为 `false`**（不引用 `charts-vendor`）；
- 仅 `OverviewView.vue` 与 `RecommendationOverview.vue` 异步加载 `charts-vendor`。

## 3. 浏览器运行时指标（Playwright Chromium）
- 访问 `/admin/logs` 时 `charts-vendor` 网络请求数：`0`；
- `/admin/overview` 导航至图表 Canvas 可见耗时：`213 ms`（前次实测 `179–213 ms`）；
- 多次页面切换后离开图表路由，`window.__NANSHAN_CHART_INSTANCES__`：`0`（无实例泄漏）；
- JS 堆内存（`performance.memory.usedJSHeapSize`）：约 `37.3 MB`。
