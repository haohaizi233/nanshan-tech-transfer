# 05. AI 推荐概览与趋势图重构说明（Batch C / H4）

## 1. 页面改造要点（`RecommendationOverview.vue`）
- **移除旧 SVG 实现**：删除 `<svg class="trend-svg">` 及 `trendMax`、`yLabels`、`createPointList`、`createSmoothPath` 等手工计算逻辑。
- **卡片结构升级**：通过 `ChartPanel` 统一承载标题（`近 {activeWindowDays} 日推荐趋势`）、只读日期范围徽章（与顶部 7/30/90 天选择器同步）、统计口径说明（`按推荐请求创建日期（Asia/Shanghai）统计同群体执行结果`）及数据一致性告警徽章。
- **曲线与坐标轴**：离散每日整数统计采用真实折线（`smooth: false`），主请求系列带浅蓝面积渐变，失败/超时采用红色虚线（全零时弱化透明度以免抢占主视觉）。Y 轴采用 `computeNiceScale` 仅基于当前可见系列动态计算非负整数刻度。
- **交互能力**：支持按日期聚合的浅色悬浮 Tooltip（`confine: true` 防止裁切，HTML 转义防注入）、图例点击筛选（刷新保留隐藏选择）、30 天合理抽样（保留首尾）与 90 天轻量 `dataZoom`。
- **请求竞态治理**：使用 `useAbortable` 独立双通道（`ai-overview`、`ai-funnel`）配合递增 `activeLoadSeq` 与 `activeWindowDays`，确保慢速旧窗口响应与 `finally` 不会覆盖最新选择。
