/**
 * 业务数据到标准化图表数据的适配器（Batch C / E）。
 * 严格区分 0、null、非法值与未采集状态，禁止使用 `Math.max(0, Number(raw))` 掩盖异常。
 */

import { FUNNEL_STAGE_COLORS } from './chartTheme.js'
import { isValidFiniteNumber, isValidNonNegativeInteger } from './chartFormatters.js'

export const CHART_STATES = Object.freeze({
  IDLE: 'idle',
  LOADING: 'loading',
  SUCCESS: 'success',
  EMPTY: 'empty',
  PARTIAL: 'partial',
  ERROR: 'error',
  REFRESHING: 'refreshing',
  STALE: 'stale',
})

/**
 * 为非负整数请求量/计数坐标轴计算科学的 Nice Scale。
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

function checkTrendInvariants(normalizedSeries, len) {
  const byKey = new Map(normalizedSeries.map((s) => [s.key, s.data]))
  const req = byKey.get('requests')
  const comp = byKey.get('completed')
  const res = byKey.get('withResults')
  const fail = byKey.get('failed')
  if (!req || !comp || !res || !fail) return []

  const issues = []
  for (let i = 0; i < len; i += 1) {
    const r = req[i]
    const c = comp[i]
    const w = res[i]
    const f = fail[i]
    if (r === null || c === null || w === null || f === null) continue
    if (r < c || c < w || r < f || (c + f) > r) {
      issues.push(`daily_invariant_day_${i}`)
      break
    }
  }
  return issues
}

/**
 * 标准化时间序列趋势数据。
 */
export function adaptTrendData({
  labels = [],
  dates = [],
  series = [],
  dataStatus = 'ok',
  dataQuality = 'consistent',
  unavailableReason = '',
  error = '',
  hasLoaded = true,
  valueType = 'count',
} = {}) {
  const safeLabels = Array.isArray(labels) ? labels.map((item) => String(item ?? '')) : []
  const safeDates = Array.isArray(dates) && dates.length === safeLabels.length
    ? dates.map((item) => String(item ?? ''))
    : safeLabels

  if (!hasLoaded && !error && dataStatus !== 'unavailable') {
    return {
      state: CHART_STATES.IDLE,
      labels: safeLabels,
      dates: safeDates,
      series: [],
      hasMissingGaps: false,
      hasLengthMismatch: false,
      hasInvalidValues: false,
      invalidCount: 0,
      dataQuality: 'consistent',
      dataQualityIssues: [],
      totalPoints: 0,
      errorMessage: '',
    }
  }

  if (error || dataStatus === 'unavailable') {
    return {
      state: CHART_STATES.ERROR,
      labels: safeLabels,
      dates: safeDates,
      series: [],
      hasMissingGaps: false,
      hasLengthMismatch: false,
      hasInvalidValues: false,
      invalidCount: 0,
      dataQuality: 'unavailable',
      dataQualityIssues: [],
      totalPoints: 0,
      errorMessage: error || (unavailableReason === 'table_missing' ? '统计数据源尚未初始化' : '趋势数据暂不可用'),
    }
  }

  const len = safeLabels.length
  let hasLengthMismatch = false
  let hasMissingGaps = false
  let hasInvalidValues = false
  let invalidCount = 0
  let hasAnyFinite = false
  let hasNonZero = false

  const isCountMode = valueType === 'count'

  const normalizedSeries = (Array.isArray(series) ? series : []).map((item) => {
    const rawArr = Array.isArray(item.data) ? item.data : []
    if (len > 0 && rawArr.length !== len) {
      hasLengthMismatch = true
    }

    const values = new Array(len)
    let seriesAllZero = true

    for (let i = 0; i < len; i += 1) {
      const raw = i < rawArr.length ? rawArr[i] : undefined
      if (raw === null || raw === undefined) {
        values[i] = null
        hasMissingGaps = true
        continue
      }
      const valid = isCountMode ? isValidNonNegativeInteger(raw) : (isValidFiniteNumber(raw) && Number(raw) >= 0)
      if (valid) {
        const num = Number(raw)
        values[i] = num
        hasAnyFinite = true
        if (num > 0) {
          hasNonZero = true
          seriesAllZero = false
        }
      } else {
        values[i] = null
        hasMissingGaps = true
        hasInvalidValues = true
        invalidCount += 1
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

  const localQualityIssues = checkTrendInvariants(normalizedSeries, len)
  const effectiveQuality = dataQuality === 'inconsistent' || localQualityIssues.length > 0
    ? 'inconsistent'
    : 'consistent'

  if (!hasInvalidValues && !hasMissingGaps && (dataStatus === 'empty' || (len > 0 && !hasNonZero && hasAnyFinite))) {
    return {
      state: CHART_STATES.EMPTY,
      labels: safeLabels,
      dates: safeDates,
      series: normalizedSeries,
      hasMissingGaps,
      hasLengthMismatch,
      hasInvalidValues,
      invalidCount,
      dataQuality: effectiveQuality,
      dataQualityIssues: localQualityIssues,
      totalPoints: len,
      errorMessage: '',
    }
  }

  if (len === 0 || !hasAnyFinite) {
    return {
      state: CHART_STATES.ERROR,
      labels: safeLabels,
      dates: safeDates,
      series: normalizedSeries,
      hasMissingGaps,
      hasLengthMismatch,
      hasInvalidValues,
      invalidCount,
      dataQuality: effectiveQuality,
      dataQualityIssues: localQualityIssues,
      totalPoints: len,
      errorMessage: hasInvalidValues ? '统计数据存在非法数值或格式异常' : '统计数据全部缺失或格式异常',
    }
  }

  const isPartial = dataStatus === 'partial' || hasMissingGaps || hasLengthMismatch || hasInvalidValues

  return {
    state: isPartial ? CHART_STATES.PARTIAL : CHART_STATES.SUCCESS,
    labels: safeLabels,
    dates: safeDates,
    series: normalizedSeries,
    hasMissingGaps,
    hasLengthMismatch,
    hasInvalidValues,
    invalidCount,
    dataQuality: effectiveQuality,
    dataQualityIssues: localQualityIssues,
    totalPoints: len,
    errorMessage: '',
  }
}

/**
 * 标准化推荐转化漏斗数据（Batch E）。
 * 严格区分同口径请求群体阶段与独立事件计数（rawCounts），
 * 禁止通过 Math.max/Math.min 掩盖下游大于上游的数据异常，禁止强行放大极小非零条形宽度。
 */
export function adaptFunnelData(funnel, { hasLoaded = true } = {}) {
  if (!hasLoaded || !funnel || typeof funnel !== 'object') {
    return {
      state: CHART_STATES.IDLE,
      stages: [],
      rawCounts: null,
      attributionWindowDays: 7,
      cohortWindowDays: 7,
      dataStatus: 'idle',
      dataQuality: 'consistent',
      hasOrderAnomaly: false,
    }
  }

  const dataStatus = funnel.dataStatus || 'ok'
  const rawStages = Array.isArray(funnel.stages) ? funnel.stages : []

  if (dataStatus === 'unavailable' || dataStatus === 'degraded' || rawStages.length === 0) {
    return {
      state: CHART_STATES.ERROR,
      stages: [],
      rawCounts: null,
      attributionWindowDays: funnel.attributionWindowDays || 7,
      cohortWindowDays: funnel.cohortWindowDays || funnel.windowDays || 7,
      dataStatus,
      dataQuality: funnel.dataQuality || 'unavailable',
      hasOrderAnomaly: false,
    }
  }

  let baseMax = 0
  for (const st of rawStages) {
    if (st.collected && isValidNonNegativeInteger(st.count)) {
      baseMax = Math.max(baseMax, st.count)
    }
  }

  let hasUncollected = false
  let hasInvalidStage = false
  let hasOrderAnomaly = false
  let prevCollectedCount = null

  const stages = rawStages.map((st, idx) => {
    const collected = Boolean(st.collected)
    if (!collected) hasUncollected = true
    const countValid = collected && isValidNonNegativeInteger(st.count)
    if (collected && !countValid) hasInvalidStage = true
    const count = countValid ? st.count : null

    let conversionFromPrev = null
    let dropOffFromPrev = null
    let stageOrderAnomaly = false

    if (idx === 0) {
      conversionFromPrev = count !== null && count > 0 ? 1 : null
    } else if (collected && count !== null && prevCollectedCount !== null) {
      if (count > prevCollectedCount) {
        stageOrderAnomaly = true
        hasOrderAnomaly = true
        conversionFromPrev = null
        dropOffFromPrev = null
      } else if (prevCollectedCount > 0) {
        conversionFromPrev = count / prevCollectedCount
        dropOffFromPrev = 1 - conversionFromPrev
      }
    }

    if (collected && count !== null) {
      prevCollectedCount = count
    } else {
      prevCollectedCount = null
    }

    const barWidthPct = collected && count !== null && baseMax > 0
      ? Math.round((count / baseMax) * 1000) / 10
      : 0
    const isTinyNonZero = collected && count !== null && count > 0 && barWidthPct < 1.5

    return {
      key: st.key,
      label: st.label,
      count,
      collected,
      hasInvalidCount: collected && !countValid,
      hasOrderAnomaly: stageOrderAnomaly,
      isTinyNonZero,
      color: FUNNEL_STAGE_COLORS[idx % FUNNEL_STAGE_COLORS.length],
      barWidthPct,
      conversionFromPrev,
      dropOffFromPrev,
      isFirst: idx === 0,
    }
  })

  const dataQuality = hasOrderAnomaly || funnel.dataQuality === 'inconsistent'
    ? 'inconsistent'
    : 'consistent'

  const isEmpty = stages.length > 0 && stages.every((s) => s.collected && s.count === 0)
  let state = CHART_STATES.SUCCESS
  if (isEmpty) {
    state = CHART_STATES.EMPTY
  } else if (hasUncollected || hasInvalidStage) {
    state = CHART_STATES.PARTIAL
  }

  return {
    state,
    stages,
    rawCounts: funnel.rawCounts || null,
    attributionWindowDays: funnel.attributionWindowDays || 7,
    cohortWindowDays: funnel.cohortWindowDays || funnel.windowDays || 7,
    dataStatus,
    dataQuality,
    hasOrderAnomaly,
  }
}
