# 01. 独立审查缺陷复现与修复清单

| 编号 | 缺陷现象 | 复现路径 / 原代码位置 | 修复方案 |
|---|---|---|---|
| D1 | 推荐趋势与漏斗双数据源/双时间口径不一致 | `service.py` 仅查 `ai_chat_turn` + 自然日；`ops_service.py` 优先 `ai_recommendation_fact` + `NOW()-N天` | 新增 `modules/recommendation_ops/statistics/` 统一数据层与自然日半开区间 |
| D2 | 趋势 SQL 仅判断 `jsonb_array_length(cards) > 0`，将空对象/非法 ID 计为有结果 | `service.py` 旧 SQL | 统一使用 `VALID_CARD_SQL_PREDICATE`，与 `extract_valid_card_refs()` 严格等价 |
| D3 | 缺表时 `requestCount` 返回 `0` 伪装为空数据 | `service.py:295` `0 if unavailable_reason == "table_missing" else None` | 缺表统一返回 `requestCount: None`、`dataStatus: "unavailable"`、`updatedAt: None` |
| D4 | `adaptTrendData` 将非法负数静默归零 | `chartDataAdapter.js` `Math.max(0, Number(raw))` | 改为 `isValidNonNegativeInteger()` 严格校验，非法值标记 `null` 与 `hasInvalidValues` |
| D5 | 首次加载未返回前误进入 `Empty` 状态 | `adaptTrendData` 空数组直接返回 `EMPTY`；`OverviewView.vue` 未传 `hasLoaded` | 增加 `hasLoaded` 语义，未加载前保持 `IDLE` 显示骨架屏 |
| D6 | 趋势与漏斗共用 `Promise.all` 与同一个 `dateRangeText` | `RecommendationOverview.vue` | 拆分为独立 `overviewState` / `funnelState` 与独立异步通道 |
| D7 | `formatDateTime()` 仅做字符串替换，无时区转换 | `chartFormatters.js` `text.replace('T', ' ').slice(0, 19)` | 改用 `Intl.DateTimeFormat` 按业务时区转换并校验合法性 |
| D8 | 漏斗 `Math.max(0, 1 - rate)` 掩盖下游大于上游异常，且最小宽度 6% 夸大极小值 | `chartDataAdapter.js` | 下游大于上游标记 `dataQuality: "inconsistent"`；移除 6% 下限，极小值使用边缘标记点 |
| D9 | AI 运行态缺失/未配置被二态化为 `不可达` / `0` | `RecommendationOverview.vue` 与 `service.py` 默认 `0` | 新增 `runtimeFormatters.js` 覆盖 8 项运行态三态/特殊态 |
| D10 | `setOption(notMerge: true)` 刷新/图例切换重置 90 天 `dataZoom` | `useChart.js` | 同轴长度刷新自动继承当前 `dataZoom` `[start, end]` |
