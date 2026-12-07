/**
 * 业务数据到标准化图表数据的适配器（Batch A3 / C4 / D / F）。
 * 严格区分 0、null、缺失字段与未采集状态，禁止使用 `value || 0` 掩盖异常。
 */

import { FUNNEL_STAGE_COLORS } from './chartTheme.js'
import { isValidFiniteNumber } from './chartFormatters.js'

export const CHART_STATES = Object.freeze({
  IDLE: 'idle',
  LOADING: 'loading',
  SUCCESS: 'success',
  EMPTY: 'empty',
  PARTIAL: 'partial',
  ERROR: 'error',
})

/**
 * 为非负整数请求量/计数坐标轴计算科学的 Nice Scale。
 * 保证：非负整数刻度、等距间隔对应等数值间隔、不强行设最小最大值为 10。
 */
export function computeNiceScale(rawMaxValue) {
  const safeMax = isValidFiniteNumber(rawMaxValue) && Number(rawMaxValue) > 0
    ? Number(rawMaxValue)
    : 0

  if (safeMax <= 4) {
    return { min: 0, max: 4, interval: 1 }
  }

  const targetIntervals = 5
  const roughStep = safeMax / targetIntervals
  const magnitude = 10 ** Math.floor(Math.log10(roughStep))

  for (let exp = 0; exp <= 2; exp += 1) {
    const base = magnitude * (10 ** exp)
    for (const factor of [1, 2, 5]) {
      const step = Math.max(1, Math.round(factor * base))
      const ticks = Math.ceil(safeMax / step)
      if (ticks <= targetIntervals) {
        return {
          min: 0,
          max: Math.max(step, ticks * step),
          interval: step,
        }
      }
    }
  }

  const fallbackStep = Math.max(1, Math.ceil(safeMax / targetIntervals))
  return {
    min: 0,
    max: fallbackStep * targetIntervals,
    interval: fallbackStep,
  }
}

/**
 * 标准化时间序列趋势数据。
 * @param {object} input
 * @param {string[]} input.labels - X 轴展示标签（如 MM-DD）
 * @param {string[]} [input.dates] - 完整业务日期（YYYY-MM-DD）
 * @param {Array<{key:string, name:string, color:string, data:Array, isPrimary?:boolean, dashed?:boolean, unit?:string}>} input.series
 * @param {string} [input.dataStatus] - 后端返回的 dataStatus: ok | empty | partial | unavailable
 * @param {string} [input.unavailableReason]
 * @param {string} [input.error]
 */
export function adaptTrendData({
  labels = [],
  dates = [],
  series = [],
  dataStatus = 'ok',
  unavailableReason = '',
  error = '',
} = {}) {
  const safeLabels = Array.isArray(labels) ? labels.map((item) => String(item ?? '')) : []
  const safeDates = Array.isArray(dates) && dates.length === safeLabels.length
    ? dates.map((item) => String(item ?? ''))
    : safeLabels

  if (error || dataStatus === 'unavailable') {
    return {
      state: CHART_STATES.ERROR,
      labels: safeLabels,
      dates: safeDates,
      series: [],
      hasMissingGaps: false,
      hasLengthMismatch: false,
      totalPoints: 0,
      errorMessage: error || (unavailableReason === 'table_missing' ? '统计数据源尚未初始化' : '趋势数据暂不可用'),
    }
  }

  const len = safeLabels.length
  let hasLengthMismatch = false
  let hasMissingGaps = false
  let hasAnyFinite = false
  let hasNonZero = false

  const normalizedSeries = (Array.isArray(series) ? series : []).map((item) => {
    const rawArr = Array.isArray(item.data) ? item.data : []
    if (len > 0 && rawArr.length !== len) {
      hasLengthMismatch = true
    }

    const values = new Array(len)
    let seriesAllZero = true

    for (let i = 0; i < len; i += 1) {
      const raw = i < rawArr.length ? rawArr[i] : undefined
      if (isValidFiniteNumber(raw)) {
        const num = Math.max(0, Number(raw))
        values[i] = num
        hasAnyFinite = true
        if (num > 0) {
          hasNonZero = true
          seriesAllZero = false
        }
      } else {
        values[i] = null
        hasMissingGaps = true
      }
    }

    return {
      key: item.key,
      name: item.name,
      color: item.color,
      unit: item.unit || '次',
      isPrimary: Boolean(item.isPrimary),
      dashed: Boolean(item.dashed),
      data: values,
      isAllZero: seriesAllZero,
    }
  })

  if (len === 0 || dataStatus === 'empty' || (!hasNonZero && hasAnyFinite && !hasMissingGaps)) {
    return {
      state: CHART_STATES.EMPTY,
      labels: safeLabels,
      dates: safeDates,
      series: normalizedSeries,
      hasMissingGaps,
      hasLengthMismatch,
      totalPoints: len,
      errorMessage: '',
    }
  }

  if (!hasAnyFinite) {
    return {
      state: CHART_STATES.ERROR,
      labels: safeLabels,
      dates: safeDates,
      series: normalizedSeries,
      hasMissingGaps,
      hasLengthMismatch,
      totalPoints: len,
      errorMessage: '统计数据全部缺失或格式异常',
    }
  }

  const isPartial = dataStatus === 'partial' || hasMissingGaps || hasLengthMismatch

  return {
    state: isPartial ? CHART_STATES.PARTIAL : CHART_STATES.SUCCESS,
    labels: safeLabels,
    dates: safeDates,
    series: normalizedSeries,
    hasMissingGaps,
    hasLengthMismatch,
    totalPoints: len,
    errorMessage: '',
  }
}

/**
 * 标准化推荐转化漏斗数据（Batch F）。
 * 严格区分同口径请求群体阶段与独立事件计数（rawCounts）。
 * 分母为 0 时转化率返回 null（不可计算），未采集阶段保留 collected: false。
 */
export function adaptFunnelData(funnel) {
  if (!funnel || typeof funnel !== 'object') {
    return {
      state: CHART_STATES.IDLE,
      stages: [],
      rawCounts: null,
      attributionWindowDays: 7,
      cohortWindowDays: 7,
      dataStatus: 'unavailable',
    }
  }

  const dataStatus = funnel.dataStatus || 'ok'
  const rawStages = Array.isArray(funnel.stages) ? funnel.stages : []

  if (dataStatus === 'unavailable' || (dataStatus === 'degraded' && rawStages.length === 0)) {
    return {
      state: CHART_STATES.ERROR,
      stages: [],
      rawCounts: null,
      attributionWindowDays: funnel.attributionWindowDays || 7,
      cohortWindowDays: funnel.cohortWindowDays || funnel.windowDays || 7,
      dataStatus,
    }
  }

  let baseMax = 0
  for (const st of rawStages) {
    if (st.collected && isValidFiniteNumber(st.count)) {
      baseMax = Math.max(baseMax, Number(st.count))
    }
  }

  let hasUncollected = false
  let prevCollectedCount = null

  const stages = rawStages.map((st, idx) => {
    const collected = Boolean(st.collected)
    if (!collected) hasUncollected = true
    const count = collected && isValidFiniteNumber(st.count) ? Number(st.count) : null

    let conversionFromPrev = null
    let dropOffFromPrev = null
    if (idx === 0) {
      conversionFromPrev = count !== null && count > 0 ? 1 : null
    } else if (collected && count !== null && prevCollectedCount !== null && prevCollectedCount > 0) {
      conversionFromPrev = count / prevCollectedCount
      dropOffFromPrev = Math.max(0, 1 - conversionFromPrev)
    }

    if (collected && count !== null) {
      prevCollectedCount = count
    } else {
      prevCollectedCount = null
    }

    const barWidthPct = collected && count !== null && baseMax > 0
      ? Math.max(count > 0 ? 6 : 0, Math.round((count / baseMax) * 1000) / 10)
      : 0

    return {
      key: st.key,
      label: st.label,
      count,
      collected,
      color: FUNNEL_STAGE_COLORS[idx % FUNNEL_STAGE_COLORS.length],
      barWidthPct,
      conversionFromPrev,
      dropOffFromPrev,
      isFirst: idx === 0,
    }
  })

  const isEmpty = stages.length > 0 && stages.every((s) => s.collected && s.count === 0)
  let state = CHART_STATES.SUCCESS
  if (dataStatus === 'degraded') {
    state = CHART_STATES.ERROR
  } else if (isEmpty) {
    state = CHART_STATES.EMPTY
  } else if (hasUncollected) {
    state = CHART_STATES.PARTIAL
  }

  return {
    state,
    stages,
    rawCounts: funnel.rawCounts || null,
    attributionWindowDays: funnel.attributionWindowDays || 7,
    cohortWindowDays: funnel.cohortWindowDays || funnel.windowDays || 7,
    dataStatus,
  }
}
