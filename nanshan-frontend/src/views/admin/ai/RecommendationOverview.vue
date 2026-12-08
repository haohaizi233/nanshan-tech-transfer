<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useAbortable } from '../../../api/useAbortable'
import ChartPanel from '../../../components/charts/ChartPanel.vue'
import FunnelChart from '../../../components/charts/FunnelChart.vue'
import TrendChart from '../../../components/charts/TrendChart.vue'
import { adaptFunnelData, adaptTrendData } from '../../../utils/charts/chartDataAdapter.js'
import {
  DEFAULT_BUSINESS_TIMEZONE,
  formatDateRange,
  formatDateTime,
  formatMs,
  formatNumber,
} from '../../../utils/charts/chartFormatters.js'
import { evaluateStrictRate } from '../../../utils/charts/metricQuality.js'
import { formatRuntimeSnapshot } from '../../../utils/charts/runtimeFormatters.js'
import { CHART_COLORS } from '../../../utils/charts/chartTheme.js'

const { createChannel } = useAbortable({ abortOnDeactivate: true })
const overviewChannel = createChannel('ai-overview')
const funnelChannel = createChannel('ai-funnel')

const days = ref(7)
const overview = ref(null)
const funnel = ref(null)

const overviewState = reactive({
  targetDays: 7,
  activeDays: 7,
  dateRange: null,
  timezone: DEFAULT_BUSINESS_TIMEZONE,
  loading: false,
  hasLoaded: false,
  error: '',
  lastUpdatedAt: '',
  reqSeq: 0,
  dataQuality: 'consistent',
})

const funnelState = reactive({
  targetDays: 7,
  activeDays: 7,
  dateRange: null,
  timezone: DEFAULT_BUSINESS_TIMEZONE,
  loading: false,
  hasLoaded: false,
  error: '',
  lastUpdatedAt: '',
  reqSeq: 0,
  dataQuality: 'consistent',
})

const loadOverviewData = async (targetDays = days.value) => {
  const seq = ++overviewState.reqSeq
  overviewState.targetDays = targetDays
  overviewState.loading = true
  overviewState.error = ''

  try {
    const res = await overviewChannel.runDetailed('/admin/ai/overview', { params: { days: targetDays } })
    if (seq !== overviewState.reqSeq) return

    if (res.status === 'ok' && res.data) {
      if (res.data.dataStatus === 'unavailable') {
        const msg = res.data.unavailableReason === 'table_missing'
          ? '统计数据源尚未初始化'
          : '推荐统计查询失败'
        overviewState.error = msg
        return
      }

      overview.value = res.data
      overviewState.hasLoaded = true
      overviewState.activeDays = Number(res.data.windowDays || targetDays)
      overviewState.dateRange = res.data.dateRange || null
      overviewState.timezone = res.data.timezone || DEFAULT_BUSINESS_TIMEZONE
      overviewState.dataQuality = res.data.dataQuality || 'consistent'
      overviewState.error = ''
      if (res.data.updatedAt) {
        overviewState.lastUpdatedAt = res.data.updatedAt
      }
    } else if (res.status === 'error' || res.status === 'timeout') {
      overviewState.error = res.error?.message || 'AI 推荐概览加载失败'
    }
  } finally {
    if (seq === overviewState.reqSeq) {
      overviewState.loading = false
    }
  }
}

const loadFunnelData = async (targetDays = days.value) => {
  const seq = ++funnelState.reqSeq
  funnelState.targetDays = targetDays
  funnelState.loading = true
  funnelState.error = ''

  try {
    const res = await funnelChannel.runDetailed('/admin/ai/funnel', { params: { days: targetDays } })
    if (seq !== funnelState.reqSeq) return

    if (res.status === 'ok' && res.data) {
      if (res.data.dataStatus === 'unavailable' || res.data.dataStatus === 'degraded') {
        const msg = res.data.unavailableReason === 'table_missing'
          ? '转化漏斗数据源尚未初始化'
          : '转化漏斗统计查询失败'
        funnelState.error = msg
        return
      }

      funnel.value = res.data
      funnelState.hasLoaded = true
      funnelState.activeDays = Number(res.data.cohortWindowDays || res.data.windowDays || targetDays)
      funnelState.dateRange = res.data.dateRange || null
      funnelState.timezone = res.data.timezone || DEFAULT_BUSINESS_TIMEZONE
      funnelState.dataQuality = res.data.dataQuality || 'consistent'
      funnelState.error = ''
      if (res.data.updatedAt) {
        funnelState.lastUpdatedAt = res.data.updatedAt
      }
    } else if (res.status === 'error' || res.status === 'timeout') {
      funnelState.error = res.error?.message || '转化漏斗加载失败'
    }
  } finally {
    if (seq === funnelState.reqSeq) {
      funnelState.loading = false
    }
  }
}

const loadAll = () => {
  const targetDays = days.value
  void loadOverviewData(targetDays)
  void loadFunnelData(targetDays)
}

watch(days, () => {
  loadAll()
})

onMounted(() => {
  loadAll()
})

const metrics = computed(() => overview.value?.metrics || {})
const trends = computed(
  () => overview.value?.trends || { labels: [], dates: [], requests: [], completed: [], withResults: [], failed: [] },
)

const overviewDateRangeText = computed(() => {
  const dr = overviewState.dateRange || overview.value?.dateRange
  if (dr?.start && dr?.end) {
    return formatDateRange(dr.start, dr.end)
  }
  const dates = trends.value?.dates
  if (Array.isArray(dates) && dates.length > 0) {
    return formatDateRange(dates[0], dates[dates.length - 1])
  }
  return ''
})

const funnelDateRangeText = computed(() => {
  const dr = funnelState.dateRange || funnel.value?.dateRange
  if (dr?.start && dr?.end) {
    return formatDateRange(dr.start, dr.end)
  }
  return ''
})

const lastUpdatedText = computed(() => formatDateTime(
  overviewState.lastUpdatedAt || overview.value?.updatedAt,
  { timezone: overviewState.timezone },
))

const funnelLastUpdatedText = computed(() => formatDateTime(
  funnelState.lastUpdatedAt || funnel.value?.updatedAt,
  { timezone: funnelState.timezone },
))

const trendSubtitle = computed(() => {
  const tz = overviewState.timezone || DEFAULT_BUSINESS_TIMEZONE
  return `统计口径：按推荐请求创建日期（${tz}）统计同群体执行结果`
})

const funnelSubtitle = computed(() => {
  const tz = funnelState.timezone || DEFAULT_BUSINESS_TIMEZONE
  const attrDays = funnel.value?.attributionWindowDays || funnelState.activeDays
  return `统计口径：近 ${funnelState.activeDays} 日推荐请求群体（${tz}），叠加 ${attrDays} 天闭环归因窗口`
})

const metricDefs = computed(() => overview.value?.metricDefinitions || {})

const successRateView = computed(() => {
  const def = metricDefs.value.successRate || {}
  return evaluateStrictRate(metrics.value.successRate, {
    numerator: def.numerator ?? metrics.value.completedCount,
    denominator: def.denominator ?? metrics.value.requestCount,
    collected: def.collected !== false,
    collectionHealth: def.collectionHealth ?? null,
  })
})
const withResultsRateView = computed(() => {
  const def = metricDefs.value.withResultsRate || {}
  return evaluateStrictRate(metrics.value.withResultsRate, {
    numerator: def.numerator ?? metrics.value.withResultsCount,
    denominator: def.denominator ?? metrics.value.completedCount,
    collected: def.collected !== false,
    collectionHealth: def.collectionHealth ?? null,
  })
})
const requestClickRateView = computed(() => {
  const def = metricDefs.value.requestClickRate || {}
  return evaluateStrictRate(metrics.value.requestClickRate, {
    collected: def.collected ?? (overview.value?.clickCollected !== false),
    collectionHealth: def.collectionHealth ?? overview.value?.collectionHealth?.click ?? null,
    numerator: def.numerator ?? metrics.value.clickedCount,
    denominator: def.denominator ?? metrics.value.requestCount,
  })
})
const exposedRequestClickRateView = computed(() => {
  const def = metricDefs.value.exposedRequestClickRate || {}
  return evaluateStrictRate(metrics.value.exposedRequestClickRate, {
    collected: def.collected ?? (overview.value?.clickCollected !== false && overview.value?.impressionCollected !== false),
    collectionHealth: def.collectionHealth ?? overview.value?.collectionHealth?.click ?? null,
    numerator: def.numerator ?? metrics.value.clickedCount,
    denominator: def.denominator ?? metrics.value.exposedCount,
  })
})
const cooperationRateView = computed(() => {
  const def = metricDefs.value.cooperationRate || {}
  return evaluateStrictRate(metrics.value.cooperationRate, {
    collected: def.collected ?? (overview.value?.cooperationCollected !== false),
    collectionHealth: def.collectionHealth ?? overview.value?.collectionHealth?.cooperation ?? null,
    numerator: def.numerator ?? metrics.value.cooperationCount,
    denominator: def.denominator ?? metrics.value.requestCount,
  })
})

function rateTooltip(view, label) {
  if (!view) return label
  if (view.status === 'anomaly') return `${label}：数据校验异常（${view.reason}）`
  if (view.status === 'uncollected') return `${label}：埋点尚未采集或数据源不可用`
  if (view.status === 'uncomputable') return `${label}：当前分母为空，暂无可计算样本`
  if (view.collectionHealth === 'disabled') return `${label}：实时采集已关闭，当前仅展示历史数据`
  if (view.collectionHealth === 'ready') return `${label}：采集通道就绪，暂无触发事件`
  return `${label}：统计口径校验通过`
}

const cohortSourceNotice = computed(() => {
  const src = overview.value?.cohortSource
  if (src === 'legacy_only') {
    return '推荐事实数据源当前不可用，已降级为历史会话记录统计（已清空会话的历史请求可能未计入）。'
  }
  if (src === 'fact_only') {
    return '历史会话数据源当前不可用，已降级为推荐事实表统计。'
  }
  return ''
})

const latencySubtext = computed(() => {
  const avg = formatMs(metrics.value.avgLatencyMs)
  const exact = overview.value?.exactLatencySampleCount ?? 0
  const estimated = overview.value?.estimatedLatencySampleCount ?? 0
  const status = overview.value?.latencyDataStatus
  if (status === 'estimated_only') return `平均：${avg}（仅历史估算样本 ${estimated} 条）`
  if (status === 'partial') return `平均：${avg}（精确 ${exact} 条，已排除历史估算 ${estimated} 条）`
  return `平均耗时：${avg}（精确样本 ${exact} 条）`
})

const adaptedTrend = computed(() => adaptTrendData({
  labels: trends.value.labels || [],
  dates: trends.value.dates || [],
  hasLoaded: overviewState.hasLoaded,
  dataStatus: overview.value?.dataStatus || (overviewState.hasLoaded ? 'ok' : 'idle'),
  dataQuality: overview.value?.dataQuality || 'consistent',
  unavailableReason: overview.value?.unavailableReason || '',
  error: !overview.value ? overviewState.error : '',
  series: [
    {
      key: 'requests',
      name: '总请求',
      color: CHART_COLORS.primary,
      data: trends.value.requests || [],
      isPrimary: true,
      unit: '次',
    },
    {
      key: 'completed',
      name: '执行完成',
      color: CHART_COLORS.success,
      data: trends.value.completed || [],
      unit: '次',
    },
    {
      key: 'withResults',
      name: '返回结果',
      color: CHART_COLORS.warning,
      data: trends.value.withResults || [],
      unit: '次',
    },
    {
      key: 'failed',
      name: '失败/超时',
      color: CHART_COLORS.danger,
      data: trends.value.failed || [],
      dashed: true,
      unit: '次',
    },
  ],
}))

const adaptedFunnel = computed(() => adaptFunnelData(funnel.value, { hasLoaded: funnelState.hasLoaded }))

const zeroSummaryText = computed(() => `请求量：${formatNumber(metrics.value.requestCount)}`)

const runtimeChips = computed(() => formatRuntimeSnapshot(overview.value?.runtime, {
  loaded: overviewState.hasLoaded,
  error: Boolean(overviewState.error && !overview.value),
}))
</script>

<template>
  <div class="ai-overview">
    <div class="toolbar">
      <div class="meta-text">
        <span>统计更新时间：{{ lastUpdatedText }}</span>
        <span>样本量：{{ formatNumber(metrics.requestCount) }} 次推荐请求</span>
      </div>
      <div class="toolbar-actions">
        <select
          v-model="days"
          class="window-select"
          aria-label="统计时间窗口"
        >
          <option :value="7">最近 7 天</option>
          <option :value="30">最近 30 天</option>
          <option :value="90">最近 90 天</option>
        </select>
        <button
          type="button"
          class="primary-btn"
          :disabled="overviewState.loading && funnelState.loading"
          @click="loadAll"
        >
          {{ (overviewState.loading || funnelState.loading) ? '刷新中…' : '刷新' }}
        </button>
      </div>
    </div>

    <div
      v-if="cohortSourceNotice"
      class="source-notice"
      role="status"
    >
      {{ cohortSourceNotice }}
    </div>

    <div
      v-if="overviewState.error && !overview"
      class="error-banner"
    >
      <span>{{ overviewState.error }}</span>
      <button
        type="button"
        @click="loadOverviewData(days)"
      >
        重试
      </button>
    </div>

    <section class="kpi-grid">
      <div class="kpi-card" data-kpi="requestCount">
        <div class="kpi-label">AI 推荐请求量</div>
        <div class="kpi-value">{{ formatNumber(metrics.requestCount) }}</div>
        <div class="kpi-sub">近 {{ overviewState.activeDays }} 天同口径推荐请求群体</div>
      </div>
      <div class="kpi-card" data-kpi="successRate">
        <div class="kpi-label">推荐成功率</div>
        <div
          class="kpi-value"
          :class="{ anomaly: successRateView.isAnomaly, muted: successRateView.status === 'uncomputable' }"
          :title="rateTooltip(successRateView, '推荐成功率')"
        >
          {{ successRateView.text }}
        </div>
        <div class="kpi-sub">
          已完成 {{ formatNumber(metrics.completedCount) }} / 请求 {{ formatNumber(metrics.requestCount) }}
        </div>
      </div>
      <div class="kpi-card" data-kpi="withResultsRate">
        <div class="kpi-label">有结果请求占比</div>
        <div
          class="kpi-value"
          :class="{ anomaly: withResultsRateView.isAnomaly, muted: withResultsRateView.status === 'uncomputable' }"
          :title="rateTooltip(withResultsRateView, '有结果请求占比')"
        >
          {{ withResultsRateView.text }}
        </div>
        <div class="kpi-sub">
          有效结果 {{ formatNumber(metrics.withResultsCount) }} / 已完成 {{ formatNumber(metrics.completedCount) }}
        </div>
      </div>
      <div class="kpi-card" data-kpi="requestClickRate">
        <div class="kpi-label">推荐请求点击率</div>
        <div
          class="kpi-value"
          :class="{
            anomaly: requestClickRateView.isAnomaly,
            muted: requestClickRateView.status === 'uncollected' || requestClickRateView.status === 'uncomputable',
          }"
          :title="rateTooltip(requestClickRateView, '推荐请求点击率')"
        >
          {{ requestClickRateView.text }}
        </div>
        <div class="kpi-sub">
          曝光后请求转化率：{{ exposedRequestClickRateView.text }}
        </div>
      </div>
      <div class="kpi-card" data-kpi="cooperationRate">
        <div class="kpi-label">合作对接申请率</div>
        <div
          class="kpi-value"
          :class="{
            anomaly: cooperationRateView.isAnomaly,
            muted: cooperationRateView.status === 'uncollected' || cooperationRateView.status === 'uncomputable',
          }"
          :title="rateTooltip(cooperationRateView, '合作对接申请率')"
        >
          {{ cooperationRateView.text }}
        </div>
        <div class="kpi-sub">
          {{ cooperationRateView.status === 'uncollected' ? '合作归因暂未启用或不可用' : '同群体闭环归因（严格前置曝光+点击）' }}
        </div>
      </div>
      <div class="kpi-card" data-kpi="p95LatencyMs">
        <div class="kpi-label">P95 请求完成耗时</div>
        <div class="kpi-value">{{ formatMs(metrics.p95LatencyMs) }}</div>
        <div class="kpi-sub">{{ latencySubtext }}</div>
      </div>
    </section>

    <ChartPanel
      :title="`近 ${overviewState.activeDays} 日推荐趋势`"
      :subtitle="trendSubtitle"
      :date-range-text="overviewDateRangeText"
    >
      <template #actions>
        <span
          v-if="adaptedTrend.dataQuality === 'inconsistent' || overviewState.dataQuality === 'inconsistent'"
          class="quality-badge"
        >
          数据一致性异常
        </span>
      </template>

      <TrendChart
        :adapted="adaptedTrend"
        :loading="overviewState.loading"
        :has-loaded="overviewState.hasLoaded"
        :error="overviewState.error"
        :window-days="overviewState.activeDays"
        :date-range-text="overviewDateRangeText"
        :last-updated-text="lastUpdatedText"
        :zero-summary-text="zeroSummaryText"
        empty-title="当前统计周期暂无推荐请求"
        empty-description="系统产生真实 AI 推荐请求后，将自动展示趋势数据。"
        @retry="loadOverviewData(days)"
        @refresh="loadOverviewData(days)"
      />
    </ChartPanel>

    <ChartPanel
      title="推荐转化漏斗（同口径请求群体）"
      :subtitle="funnelSubtitle"
      :date-range-text="funnelDateRangeText"
    >
      <template #actions>
        <span
          v-if="adaptedFunnel.dataQuality === 'inconsistent' || funnelState.dataQuality === 'inconsistent'"
          class="quality-badge"
        >
          漏斗口径异常
        </span>
      </template>

      <FunnelChart
        :adapted="adaptedFunnel"
        :loading="funnelState.loading"
        :has-loaded="funnelState.hasLoaded"
        :error="funnelState.error"
        :date-range-text="funnelDateRangeText"
        :last-updated-text="funnelLastUpdatedText"
        @retry="loadFunnelData(days)"
        @refresh="loadFunnelData(days)"
      />
    </ChartPanel>

    <section class="panel runtime-bar">
      <div class="panel-head">
        <h2>AI 运行态快照</h2>
      </div>
      <div class="runtime-chips">
        <span
          v-for="chip in runtimeChips"
          :key="chip.key"
          class="r-chip"
          :class="chip.tone"
          :data-runtime-key="chip.key"
        >
          {{ chip.label }}：{{ chip.text }}
        </span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.meta-text {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  color: #64748b;
  font-size: 13px;
}

.toolbar-actions {
  display: flex;
  gap: 10px;
}

.window-select {
  padding: 7px 12px;
  border: 1px solid #dbe2ec;
  border-radius: 8px;
  background: #ffffff;
  color: #1e293b;
  font-size: 13px;
}

.primary-btn {
  padding: 7px 16px;
  border: 0;
  border-radius: 8px;
  background: #1677ff;
  color: #ffffff;
  font-size: 13px;
}

.primary-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.source-notice {
  margin-bottom: 14px;
  padding: 8px 14px;
  border: 1px solid #fde68a;
  border-radius: 8px;
  background: #fffbeb;
  color: #92400e;
  font-size: 12.5px;
}

.error-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  padding: 10px 16px;
  border: 1px solid #fecdd3;
  border-radius: 10px;
  background: #fff1f2;
  color: #be123c;
  font-size: 13px;
}

.error-banner button {
  padding: 4px 12px;
  border: 1px solid #fda4af;
  border-radius: 6px;
  background: #ffffff;
  color: #be123c;
  font-size: 12.5px;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.kpi-card {
  padding: 14px 16px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.kpi-label {
  margin-bottom: 6px;
  color: #64748b;
  font-size: 13px;
}

.kpi-value {
  margin-bottom: 5px;
  color: #0f172a;
  font-size: 22px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.kpi-value.muted {
  color: #64748b;
  font-size: 17px;
  font-weight: 600;
}

.kpi-value.anomaly {
  color: #be123c;
  font-size: 18px;
  font-weight: 600;
}

.kpi-sub {
  color: #64748b;
  font-size: 12px;
}

.quality-badge {
  padding: 3px 10px;
  border-radius: 999px;
  background: #fff1f2;
  border: 1px solid #fecdd3;
  color: #be123c;
  font-size: 12px;
  font-weight: 500;
}

.panel {
  margin-bottom: 16px;
  padding: 18px 20px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.panel-head h2 {
  margin: 0;
  font-size: 15px;
  color: #1e293b;
}

.runtime-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.r-chip {
  padding: 6px 12px;
  border-radius: 8px;
  background: #f1f5f9;
  color: #334155;
  font-size: 12.5px;
  font-weight: 500;
}

.r-chip.ok { background: #ecfdf5; color: #059669; }
.r-chip.warn { background: #fffbeb; color: #d97706; }
.r-chip.danger { background: #fff1f2; color: #be123c; }
.r-chip.unknown { background: #f1f5f9; color: #475569; }
.r-chip.muted { background: #f8fafc; color: #64748b; border: 1px dashed #cbd5e1; }

@media (max-width: 1400px) {
  .kpi-grid {
    gap: 12px;
    margin-bottom: 14px;
  }
  .kpi-card {
    padding: 12px 14px;
  }
  .kpi-value {
    font-size: 20px;
  }
}

@media (max-width: 1180px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
