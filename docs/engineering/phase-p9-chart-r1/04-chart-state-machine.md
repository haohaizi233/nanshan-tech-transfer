# 04. 图表数据状态机、异常校验与运行态三态

## 1. 状态定义与转换（C1 / C2）

`CHART_STATES` 定义：`idle`、`loading`、`success`、`empty`、`partial`、`error`、`refreshing`、`stale`。

- 首次未加载（`hasLoaded=false`）时 `adaptTrendData` / `adaptFunnelData` 返回 `idle`，配合 `TrendChart.vue` / `FunnelChart.vue` 的 `isInitialLoading` 展示骨架屏，杜绝请求未返回前闪现 `Empty` 或 `0` 值；
- 仅当 `hasLoaded=true`、无缺失/非法值且后端确认 `dataStatus='empty'` 或全部有效点为 `0` 时，才进入 `empty`；
- 刷新失败且已有有效旧数据时，保留旧数据（并展示旧数据所属 `dateRange`）与紧凑型 `ChartError` 提示（`stale`）。

## 2. 严格计数校验与缺表语义（C3 / C4 / C5）

- 新增 `isValidNonNegativeInteger(value)`：仅接受 `typeof value === 'number'` 且 `Number.isFinite`、`Number.isSafeInteger`、`value >= 0`；拒绝负数、小数、字符串数字、空字符串、布尔值、数组、对象、`NaN`、`Infinity` 及超安全整数；
- 非法值置为 `null` 并递增 `invalidCount`，标记 `hasInvalidValues=true` 与 `PARTIAL`（全缺失则 `ERROR`），绝不静默归零；
- 后端缺表（`table_missing`）返回 `requestCount: null` 与 `dataStatus: "unavailable"`。

## 3. 转化漏斗真实性（E2 / E3 / E4）

- 移除 `Math.max(0, 1 - conversionFromPrev)`：当下游阶段大于上游阶段时，标记 `hasOrderAnomaly=true` 与 `dataQuality='inconsistent'`，暂停递减条形绘制与转化率计算，并保留原始计数；
- 移除 `barWidthPct` 最小 `6%` 限制：按 `count / baseMax * 100` 真实比例绘制，极小非零值（`< 1.5%`）显示独立边缘圆点标记与完整 Tooltip。

## 4. AI 运行态三态治理（F）

新增 `nanshan-frontend/src/utils/charts/runtimeFormatters.js`，统一格式化 8 项指标：`AI 对话就绪`、`Agent 可达`、`Chat Worker`、`Worker 心跳`、`可用执行槽位`、`排队任务年龄`、`运行任务年龄`、`评估 Worker`。严格区分 `true`（正常）、`false`（已确认异常）、`null/undefined/未加载`（未检测）与 `unavailable/not_configured/degraded`。
