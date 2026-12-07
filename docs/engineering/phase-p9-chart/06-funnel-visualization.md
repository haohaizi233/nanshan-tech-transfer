# 06. 推荐转化漏斗升级说明（Batch F）

## 1. 组件设计（`FunnelChart.vue` + `adaptFunnelData`）
- **视觉方案**：采用横向阶梯进度条漏斗，使用从深蓝到浅蓝的 6 级语义色阶（`#1D6FF2` → `#C7E0FF`），避免夸张的 3D 漏斗。
- **展示维度**：
  - 阶段名称与同口径群体计数（或 `尚未采集`）；
  - 相对于首阶段的水平比例条；
  - 相对于上一已采集阶段的转化率与流失率。

## 2. 统计口径与边界规则
- **严格区分口径**：仅对 `funnel.stages` 中的同口径请求群体（`发起推荐` → `成功获得推荐` → `返回有效卡片` → `实际曝光` → `点击推荐` → `发起合作归因`）绘制递进漏斗；`rawCounts`（独立曝光、点击、合作归因事件量）在底部独立区块展示并注明归因窗口天数。
- **未采集处理**：`collected === false` 的阶段显示条纹占位与 `尚未采集` 标签，不折算为 `0%` 转化率。
- **零分母保护**：上一阶段计数为 `0` 或 `null` 时，转化率返回 `null` 并展示 `不可计算`，避免误导性的 `0%` 或 `100%`。

> [!NOTE]
> **Phase P9-Chart-R1 勘误（2026-12-07）**：
> 合作归因（`ai_cooperation_attribution` + `cooperation_intent`）在后端已实现并启用，不再无条件标为「Batch C 尚未采集」。现由 `statistics/aggregation.py` 动态探测表可用性并输出 `cooperationCollected`；`adaptFunnelData` 已移除 `Math.max(0, ...)` 与最小 6% 条形宽度限制。详情见 `docs/engineering/phase-p9-chart-r1/04-chart-state-machine.md`。
