import test from 'node:test'
import assert from 'node:assert/strict'

import {
  CHART_STATES,
  adaptFunnelData,
  adaptTrendData,
  computeNiceScale,
} from '../src/utils/charts/chartDataAdapter.js'
import {
  escapeHtml,
  formatCompactAxis,
  formatDateTime,
  formatMs,
  formatNumber,
  formatRate,
  isValidNonNegativeInteger,
} from '../src/utils/charts/chartFormatters.js'
import { formatRuntimeSnapshot } from '../src/utils/charts/runtimeFormatters.js'
import { evaluateStrictRate } from '../src/utils/charts/metricQuality.js'
import { buildTrendOption } from '../src/utils/charts/chartOptions.js'
import { CHART_COLORS } from '../src/utils/charts/chartTheme.js'

const BASE_SERIES = (overrides = {}) => [
  { key: 'requests', name: '总请求', color: CHART_COLORS.primary, data: overrides.requests ?? [], isPrimary: true },
  { key: 'completed', name: '执行完成', color: CHART_COLORS.success, data: overrides.completed ?? [] },
  { key: 'withResults', name: '返回结果', color: CHART_COLORS.warning, data: overrides.withResults ?? [] },
  { key: 'failed', name: '失败/超时', color: CHART_COLORS.danger, data: overrides.failed ?? [], dashed: true },
]

test('1. 全零请求进入 empty 状态且不渲染误导性红线', () => {
  const labels = ['12-01', '12-02', '12-03', '12-04', '12-05', '12-06', '12-07']
  const adapted = adaptTrendData({
    labels,
    dates: labels.map((l) => `2026-${l}`),
    dataStatus: 'empty',
    series: BASE_SERIES({
      requests: [0, 0, 0, 0, 0, 0, 0],
      completed: [0, 0, 0, 0, 0, 0, 0],
      withResults: [0, 0, 0, 0, 0, 0, 0],
      failed: [0, 0, 0, 0, 0, 0, 0],
    }),
  })
  assert.equal(adapted.state, CHART_STATES.EMPTY)

  const adaptedImplicitZero = adaptTrendData({
    labels,
    series: BASE_SERIES({
      requests: [0, 0, 0, 0, 0, 0, 0],
      completed: [0, 0, 0, 0, 0, 0, 0],
      withResults: [0, 0, 0, 0, 0, 0, 0],
      failed: [0, 0, 0, 0, 0, 0, 0],
    }),
  })
  assert.equal(adaptedImplicitZero.state, CHART_STATES.EMPTY)
})

test('2-5. 单日 / 7 天 / 30 天 / 90 天窗口数据与 90 天 dataZoom 行为', () => {
  const single = adaptTrendData({
    labels: ['12-07'],
    dates: ['2026-12-07'],
    series: BASE_SERIES({ requests: [12], completed: [11], withResults: [9], failed: [1] }),
  })
  assert.equal(single.state, CHART_STATES.SUCCESS)
  const opt1 = buildTrendOption({ ...single, windowDays: 1 })
  assert.equal(opt1.dataZoom.length, 0)

  const d7 = Array.from({ length: 7 }, (_, i) => `12-0${i + 1}`)
  const opt7 = buildTrendOption({
    ...adaptTrendData({
      labels: d7,
      series: BASE_SERIES({
        requests: [5, 8, 12, 10, 15, 9, 20],
        completed: [5, 8, 11, 10, 14, 9, 19],
        withResults: [4, 7, 10, 8, 12, 8, 17],
        failed: [0, 0, 1, 0, 1, 0, 1],
      }),
    }),
    windowDays: 7,
  })
  assert.equal(opt7.xAxis.axisLabel.interval, 0)
  assert.equal(opt7.dataZoom.length, 0)

  const d30 = Array.from({ length: 30 }, (_, i) => `D${i + 1}`)
  const opt30 = buildTrendOption({
    ...adaptTrendData({
      labels: d30,
      series: BASE_SERIES({
        requests: d30.map((_, i) => i + 1),
        completed: d30.map((_, i) => i + 1),
        withResults: d30.map((_, i) => i),
        failed: d30.map(() => 0),
      }),
    }),
    windowDays: 30,
  })
  assert.equal(typeof opt30.xAxis.axisLabel.interval, 'function')
  assert.equal(opt30.xAxis.axisLabel.interval(0), true)
  assert.equal(opt30.xAxis.axisLabel.interval(29), true)
  assert.equal(opt30.dataZoom.length, 0)

  const d90 = Array.from({ length: 90 }, (_, i) => `D${i + 1}`)
  const opt90 = buildTrendOption({
    ...adaptTrendData({
      labels: d90,
      series: BASE_SERIES({
        requests: d90.map((_, i) => i + 2),
        completed: d90.map((_, i) => i + 1),
        withResults: d90.map((_, i) => i),
        failed: d90.map(() => 0),
      }),
    }),
    windowDays: 90,
  })
  assert.equal(opt90.dataZoom.length, 2)
  assert.equal(opt90.series[0].data.length, 90)
})

test('6-9. 区分 null 与 0、部分缺失、数组长度不一致、非法数值', () => {
  const adapted = adaptTrendData({
    labels: ['12-01', '12-02', '12-03', '12-04'],
    series: [
      { key: 'requests', name: '总请求', color: CHART_COLORS.primary, data: [10, null, 0, 'bad'] },
      { key: 'failed', name: '失败/超时', color: CHART_COLORS.danger, data: [0, undefined] },
    ],
  })
  assert.equal(adapted.state, CHART_STATES.PARTIAL)
  assert.equal(adapted.hasMissingGaps, true)
  assert.equal(adapted.hasLengthMismatch, true)
  assert.deepEqual(adapted.series[0].data, [10, null, 0, null])
  assert.deepEqual(adapted.series[1].data, [0, null, null, null])
  assert.equal(formatNumber(0), '0')
  assert.equal(formatNumber(null), '暂无数据')
  assert.equal(formatNumber(NaN), '暂无数据')
})

test('10. 极大数值与 Nice Scale 刻度覆盖 0,1,2,3,8,10,35,100,1000,100000', () => {
  const cases = [0, 1, 2, 3, 8, 10, 35, 100, 1000, 100000]
  for (const val of cases) {
    const scale = computeNiceScale(val)
    assert.equal(scale.min, 0)
    assert.equal(Number.isInteger(scale.interval), true)
    assert.equal(Number.isInteger(scale.max), true)
    assert.ok(scale.interval >= 1)
    assert.ok(scale.max >= val)
    assert.equal(scale.max % scale.interval, 0)
    const steps = scale.max / scale.interval
    assert.ok(steps >= 2 && steps <= 5, `max=${val} produced steps=${steps}`)
  }
  assert.equal(computeNiceScale(35).max, 40)
  assert.equal(computeNiceScale(35).interval, 10)
  assert.equal(computeNiceScale(8).max, 8)
  assert.equal(computeNiceScale(8).interval, 2)
  assert.equal(formatCompactAxis(100000), '10万')
  assert.equal(formatCompactAxis(12500), '12.5k')
})

test('11-13. 跨月、跨年与业务时区跨午夜日期标签透传及 Tooltip HTML 转义', () => {
  const labels = ['12-30', '12-31', '01-01', '01-02']
  const dates = ['2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02']
  const adapted = adaptTrendData({
    labels,
    dates,
    series: BASE_SERIES({
      requests: [3, 5, 2, 4],
      completed: [3, 5, 2, 4],
      withResults: [2, 4, 1, 3],
      failed: [0, 0, 0, 0],
    }),
  })
  const opt = buildTrendOption({ ...adapted, windowDays: 7 })
  const html = opt.tooltip.formatter([
    { dataIndex: 2, seriesName: '总请求', value: 2, color: CHART_COLORS.primary },
  ])
  assert.ok(html.includes('2027-01-01'))
  assert.ok(html.includes('2 次'))
  assert.equal(escapeHtml('<script>alert(1)</script>'), '&lt;script&gt;alert(1)&lt;/script&gt;')
})

test('14. 数据源异常时返回 error 状态而非伪造零值', () => {
  const adapted = adaptTrendData({
    labels: ['12-01', '12-02'],
    dataStatus: 'unavailable',
    unavailableReason: 'query_failed',
    series: BASE_SERIES({ requests: [null, null] }),
  })
  assert.equal(adapted.state, CHART_STATES.ERROR)
  assert.equal(adapted.series.length, 0)
})

test('15. 图例筛选动态重算 Y 轴且全隐藏时仅保留空系列集', () => {
  const adapted = adaptTrendData({
    labels: ['12-01', '12-02'],
    series: BASE_SERIES({
      requests: [100, 200],
      completed: [90, 180],
      withResults: [80, 150],
      failed: [1, 2],
    }),
  })
  const onlyFailed = buildTrendOption({
    ...adapted,
    visibleKeys: new Set(['failed']),
  })
  assert.equal(onlyFailed.yAxis.max, 4)
  assert.equal(onlyFailed.series.length, 1)

  const noneVisible = buildTrendOption({
    ...adapted,
    visibleKeys: new Set(),
  })
  assert.equal(noneVisible.series.length, 0)
})

test('16-17. 漏斗分母为 0 显示不可计算，未采集阶段保持尚未采集', () => {
  const funnel = adaptFunnelData({
    dataStatus: 'ok',
    windowDays: 7,
    attributionWindowDays: 7,
    rawCounts: { impressions: 0, clicks: 0, cooperations: 0 },
    stages: [
      { key: 'requested', label: '发起推荐', count: 10, collected: true },
      { key: 'completed', label: '成功获得推荐', count: 0, collected: true },
      { key: 'with_results', label: '返回有效卡片', count: 0, collected: true },
      { key: 'cooperation', label: '发起合作归因', count: null, collected: false },
    ],
  })
  assert.equal(funnel.state, CHART_STATES.PARTIAL)
  assert.equal(funnel.stages[1].conversionFromPrev, 0)
  assert.equal(funnel.stages[2].conversionFromPrev, null)
  assert.equal(formatRate(funnel.stages[2].conversionFromPrev, { uncomputable: true }), '不可计算')
  assert.equal(funnel.stages[3].collected, false)
  assert.equal(formatNumber(funnel.stages[3].count, { uncollected: true }), '尚未采集')
  assert.equal(formatMs(null), '暂无数据')
})

test('18. 递增请求序列号机制防止过期响应覆盖最新状态', async () => {
  let activeSeq = 0
  let stateDays = 7

  async function simulateFetch(targetDays, delayMs) {
    const seq = ++activeSeq
    await new Promise((r) => setTimeout(r, delayMs))
    if (seq !== activeSeq) return false
    stateDays = targetDays
    return true
  }

  const slow7 = simulateFetch(7, 40)
  const fast90 = simulateFetch(90, 5)
  const [res7, res90] = await Promise.all([slow7, fast90])
  assert.equal(res90, true)
  assert.equal(res7, false)
  assert.equal(stateDays, 90)
})

test('19. 首次未加载(hasLoaded=false)进入 idle 而非 empty；严格整数计数校验拒绝非法类型', () => {
  const idle = adaptTrendData({ hasLoaded: false, labels: [], series: [] })
  assert.equal(idle.state, CHART_STATES.IDLE)

  const invalidSamples = [-1, 1.5, NaN, Infinity, -Infinity, '12', '', true, false, [], {}, Number.MAX_SAFE_INTEGER + 1]
  for (const bad of invalidSamples) {
    assert.equal(isValidNonNegativeInteger(bad), false, `expected invalid: ${String(bad)}`)
  }
  assert.equal(isValidNonNegativeInteger(0), true)
  assert.equal(isValidNonNegativeInteger(42), true)

  const adapted = adaptTrendData({
    labels: ['12-01', '12-02', '12-03'],
    hasLoaded: true,
    series: [
      { key: 'requests', name: '总请求', color: CHART_COLORS.primary, data: [-5, '10', 8] },
    ],
  })
  assert.equal(adapted.state, CHART_STATES.PARTIAL)
  assert.equal(adapted.hasInvalidValues, true)
  assert.equal(adapted.invalidCount, 2)
  assert.deepEqual(adapted.series[0].data, [null, null, 8])
})

test('20. 业务时区格式化覆盖 UTC/偏移/跨年/纯日期/非法时区与非法时间', () => {
  assert.equal(formatDateTime('2026-12-07T10:00:00Z', { timezone: 'Asia/Shanghai' }), '2026-12-07 18:00:00')
  assert.equal(formatDateTime('2026-12-07T18:00:00+08:00', { timezone: 'Asia/Shanghai' }), '2026-12-07 18:00:00')
  assert.equal(formatDateTime('2026-12-31T16:00:00Z', { timezone: 'Asia/Shanghai' }), '2027-01-01 00:00:00')
  assert.equal(formatDateTime('2027-01-01T00:00:00+08:00', { timezone: 'Asia/Shanghai' }), '2027-01-01 00:00:00')
  assert.equal(formatDateTime('2026-12-07', { timezone: 'Asia/Shanghai' }), '2026-12-07')
  assert.equal(formatDateTime('2026-12-07T10:00:00Z', { timezone: 'Invalid/Zone' }), '2026-12-07 18:00:00')
  assert.equal(formatDateTime('not-a-date'), '时间不可用')
  assert.equal(formatDateTime(null), '未检测')
})

test('21. 漏斗下游大于上游标记口径异常且不掩盖，极小非零值不强行拉长到 6%', () => {
  const anomaly = adaptFunnelData({
    dataStatus: 'ok',
    windowDays: 7,
    attributionWindowDays: 7,
    stages: [
      { key: 'requested', label: '发起推荐', count: 10, collected: true },
      { key: 'completed', label: '成功获得推荐', count: 15, collected: true },
    ],
  })
  assert.equal(anomaly.dataQuality, 'inconsistent')
  assert.equal(anomaly.hasOrderAnomaly, true)
  assert.equal(anomaly.stages[1].hasOrderAnomaly, true)
  assert.equal(anomaly.stages[1].conversionFromPrev, null)
  assert.equal(anomaly.stages[1].dropOffFromPrev, null)

  const tiny = adaptFunnelData({
    dataStatus: 'ok',
    windowDays: 7,
    attributionWindowDays: 7,
    stages: [
      { key: 'requested', label: '发起推荐', count: 100000, collected: true },
      { key: 'completed', label: '成功获得推荐', count: 1, collected: true },
    ],
  })
  assert.equal(tiny.stages[1].barWidthPct, 0)
  assert.equal(tiny.stages[1].isTinyNonZero, true)
})

test('22. AI 运行态三态治理：区分正常、已确认异常、未检测、未配置与已降级', () => {
  const unloaded = formatRuntimeSnapshot(null, { loaded: false })
  assert.equal(unloaded.length, 8)
  assert.ok(unloaded.every((c) => c.text === '未检测' && c.tone === 'unknown'))

  const snap = formatRuntimeSnapshot({
    agentReachable: false,
    chatWorkerAlive: true,
    chatWorkerHeartbeatFresh: null,
    executionSlotsAvailable: null,
    oldestQueuedTaskAgeSeconds: 12,
    oldestRunningTaskAgeSeconds: null,
    evaluationWorkerAlive: 'not_configured',
    readiness: { aiChatReady: false },
  }, { loaded: true })
  const byKey = Object.fromEntries(snap.map((s) => [s.key, s]))
  assert.equal(byKey.agentReachable.text, '不可达')
  assert.equal(byKey.agentReachable.tone, 'danger')
  assert.equal(byKey.chatWorkerAlive.text, '存活')
  assert.equal(byKey.chatWorkerAlive.tone, 'ok')
  assert.equal(byKey.chatWorkerHeartbeatFresh.text, '未检测')
  assert.equal(byKey.executionSlotsAvailable.text, '未检测')
  assert.equal(byKey.oldestQueuedTaskAgeSeconds.text, '12 秒')
  assert.equal(byKey.evaluationWorkerAlive.text, '未配置')
  assert.equal(byKey.evaluationWorkerAlive.tone, 'muted')
})

test('23. 严格 KPI 比例质量校验：拒绝 113.1% / 120% / -5% 等异常比例且不 clamp', () => {
  const over100 = evaluateStrictRate(1.131)
  assert.equal(over100.status, 'anomaly')
  assert.equal(over100.text, '数据异常')
  assert.equal(over100.isAnomaly, true)
  assert.equal(over100.rawValue, 1.131)

  const over120 = evaluateStrictRate(1.2)
  assert.equal(over120.status, 'anomaly')
  assert.equal(over120.text, '数据异常')

  const neg = evaluateStrictRate(-0.05)
  assert.equal(neg.status, 'anomaly')
  assert.equal(neg.text, '数据异常')

  const realZero = evaluateStrictRate(0, { denominator: 100 })
  assert.equal(realZero.status, 'ok')
  assert.equal(realZero.text, '0.0%')

  const uncomputable = evaluateStrictRate(null)
  assert.equal(uncomputable.status, 'uncomputable')
  assert.equal(uncomputable.text, '暂无数据')

  const uncollected = evaluateStrictRate(null, { collected: false })
  assert.equal(uncollected.status, 'uncollected')
  assert.equal(uncollected.text, '尚未采集')

  const badNaN = evaluateStrictRate(NaN)
  assert.equal(badNaN.status, 'anomaly')
  assert.equal(badNaN.text, '数据异常')
})

test('24. 严格 KPI 分子/分母交叉校验矩阵（16 项边界与数学一致性）', () => {
  // 1. 正常比例
  assert.deepEqual(
    { status: evaluateStrictRate(0.65, { denominator: 100 }).status, text: evaluateStrictRate(0.65, { denominator: 100 }).text },
    { status: 'ok', text: '65.0%' },
  )
  // 2. 真实 0%
  assert.equal(evaluateStrictRate(0, { numerator: 0, denominator: 100 }).text, '0.0%')
  // 3. null + 分母 100 -> 暂无数据
  assert.equal(evaluateStrictRate(null, { denominator: 100 }).text, '暂无数据')
  // 4. 有比例但分母为 0 -> 数据异常
  assert.equal(evaluateStrictRate(0.65, { denominator: 0 }).status, 'anomaly')
  // 5. 有比例但分母为 null -> 不得显示 65.0%
  const missNull = evaluateStrictRate(0.65, { denominator: null })
  assert.equal(missNull.status, 'anomaly')
  assert.equal(missNull.reason, 'missing_denominator')
  // 6. 有比例但分母为 undefined -> 不得显示 65.0%
  const missUndef = evaluateStrictRate(0.65, { denominator: undefined })
  assert.equal(missUndef.status, 'anomaly')
  assert.equal(missUndef.reason, 'missing_denominator')
  // 7-10. 越界 / NaN / Infinity
  assert.equal(evaluateStrictRate(1.131, { denominator: 100 }).status, 'anomaly')
  assert.equal(evaluateStrictRate(-0.05, { denominator: 100 }).status, 'anomaly')
  assert.equal(evaluateStrictRate(NaN, { denominator: 100 }).status, 'anomaly')
  assert.equal(evaluateStrictRate(Infinity, { denominator: 100 }).status, 'anomaly')
  // 11. 分子/分母交叉一致
  assert.equal(evaluateStrictRate(0.65, { numerator: 65, denominator: 100 }).text, '65.0%')
  // 12. 分子/分母与比例不一致（65/100 != 0.95）
  const mismatch = evaluateStrictRate(0.95, { numerator: 65, denominator: 100 })
  assert.equal(mismatch.status, 'anomaly')
  assert.equal(mismatch.reason, 'rate_mismatch')
  // 13. 分子大于分母
  const numGtDen = evaluateStrictRate(0.8, { numerator: 120, denominator: 100 })
  assert.equal(numGtDen.status, 'anomaly')
  assert.equal(numGtDen.reason, 'numerator_gt_denominator')
  // 14. 非法负分子或小数分母
  assert.equal(evaluateStrictRate(0.5, { numerator: -1, denominator: 100 }).reason, 'invalid_numerator')
  assert.equal(evaluateStrictRate(0.5, { numerator: 1, denominator: 1.5 }).reason, 'invalid_denominator')
  // 15. 实时采集关闭但历史表可读（collected=true, collectionHealth=disabled）仍可展示历史比例
  const histOk = evaluateStrictRate(0.25, { collected: true, collectionHealth: 'disabled', numerator: 1, denominator: 4 })
  assert.equal(histOk.status, 'ok')
  assert.equal(histOk.text, '25.0%')
  assert.equal(histOk.collectionHealth, 'disabled')
  // 16. 数据源不可用（collected=false, collectionHealth=unavailable）
  const unavail = evaluateStrictRate(null, { collected: false, collectionHealth: 'unavailable' })
  assert.equal(unavail.status, 'uncollected')
  assert.equal(unavail.text, '统计暂不可用')
})
