# 09. 多分辨率与状态机视觉证据清单（Batch I6）

所有截图均由 `nanshan-frontend/e2e/admin-charts.spec.js` 在真实 Chromium 浏览器中渲染生成，存放于 `docs/engineering/phase-p9-chart-r1/screenshots/`：

## 1. 9 类核心状态截图

- `01-initial-loading.png`：首次加载骨架屏（无 0 值或 Empty 闪现）
- `02-normal-7d.png`：7 天正常趋势与转化漏斗
- `03-zoomed-90d.png`：90 天 `dataZoom` `[20, 60]` 局部缩放状态
- `04-tooltip-hover.png`：Tooltip 悬浮展示（含 `2026-12-04`、`39 次` 与 `暂无数据`）
- `05-partial-missing.png`：部分时段缺失提示与断点折线
- `06-query-error.png`：核心查询失败错误态与重试按钮
- `07-stale-refresh-error.png`：刷新失败保留上次有效数据并展示 Stale 提示，漏斗独立正常
- `08-funnel-uncollected.png`：漏斗部分阶段未采集（`尚未采集`）状态
- `09-runtime-unknown.png`：AI 运行态未检测（`未检测`）三态展示

## 2. 4 种分辨率 × 侧边栏展开/收起（8 张）

- `ai-overview-1920x1080-expanded.png` / `ai-overview-1920x1080-collapsed.png`
- `ai-overview-1600x900-expanded.png` / `ai-overview-1600x900-collapsed.png`
- `ai-overview-1366x768-expanded.png` / `ai-overview-1366x768-collapsed.png`
- `ai-overview-1280x800-expanded.png` / `ai-overview-1280x800-collapsed.png`
