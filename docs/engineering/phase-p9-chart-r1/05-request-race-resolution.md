# 05. 独立请求状态、并发竞态与生命周期收口

## 1. 独立状态与非阻塞并发（D1 / D2）

`RecommendationOverview.vue` 移除 `Promise.all`，拆分为独立的 `overviewState` 与 `funnelState`：

- 各自维护 `targetDays`、`activeDays`、`dateRange`、`timezone`、`loading`、`hasLoaded`、`error`、`lastUpdatedAt`、`reqSeq`、`dataQuality`；
- 趋势与漏斗各自独立发起与处理响应、错误、超时及 `finally` 状态清理；
- 漏斗面板固定展示 `funnelDateRangeText` 与 `funnelState.activeDays`，绝不借用趋势图日期范围。

## 2. Latest-request-wins 竞态保护（D3 / D4）

- 每个通道结合 `useAbortable` 信号取消与单调递增 `reqSeq`；
- 旧请求的响应或 `finally` 在 `seq !== state.reqSeq` 时立即丢弃，不覆盖最新请求状态；
- 已通过 `e2e/admin-charts.spec.js` 控制 7 天 / 30 天 / 90 天乱序返回（90 天先回、30 天次之、7 天最后）及 Stale 刷新失败场景验证。

## 3. ECharts 生命周期与 `setOption` 保留缩放（G1 / G2）

- `chartRegistry.js` 独立追踪 `activeInstances`、`cachedInstances`、`activeObservers`、`totalInits`、`totalDisposes`；
- `useChart.js` 在 `onDeactivated` 解绑 `ResizeObserver` 并迁移实例至缓存集合，在 `onActivated` 恢复并重算尺寸；
- `mergePreservedDataZoom()` 在同轴长度刷新或图例切换时保留用户当前 `dataZoom` `[start, end]`，仅在时间窗口切换时重置。
