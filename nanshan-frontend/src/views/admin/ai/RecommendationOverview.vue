<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useAbortable } from '../../../api/useAbortable'
import ChartPanel from '../../../components/charts/ChartPanel.vue'
import FunnelChart from '../../../components/charts/FunnelChart.vue'
import TrendChart from '../../../components/charts/TrendChart.vue'
import { adaptFunnelData, adaptTrendData } from '../../../utils/charts/chartDataAdapter.js'
import {
  formatDateRange,
  formatDateTime,
  formatMs,
  formatNumber,
  formatRate,
} from '../../../utils/charts/chartFormatters.js'
import { CHART_COLORS } from '../../../utils/charts/chartTheme.js'

const { createChannel } = useAbortable({ abortOnDeactivate: true })
const overviewChannel = createChannel('ai-overview')
const funnelChannel = createChannel('ai-funnel')

const days = ref(7)
const activeWindowDays = ref(7)
const overview = ref(null)
const funnel = ref(null)
const loading = ref(false)
const funnelLoading = ref(false)
const errorMsg = ref('')
const funnelErrorMsg = ref('')
let activeLoadSeq = 0

const loadOverview = async () => {
  const targetDays = days.value
  const loadSeq = ++activeLoadSeq
  loading.value = true
  funnelLoading.value = true
  errorMsg.value = ''
  funnelErrorMsg.value = ''

  try {
    const [ovRes, funRes] = await Promise.all([
      overviewChannel.runDetailed('/admin/ai/overview', { params: { days: targetDays } }),
      funnelChannel.runDetailed('/admin/ai/funnel', { params: { days: targetDays } }),
    ])

    if (loadSeq !== activeLoadSeq) return

    if (ovRes.status === 'ok' && ovRes.data) {
      overview.value = ovRes.data
      activeWindowDays.value = Number(ovRes.data.windowDays || targetDays)
      errorMsg.value = ovRes.data.dataStatus === 'unavailable'
        ? (ovRes.data.unavailableReason === 'table_missing' ? '统计数据源尚未初始化' : '推荐统计查询失败')
        : ''
    } else if (ovRes.status === 'error' || ovRes.status === 'timeout') {
      errorMsg.value = ovRes.error?.message || 'AI 推荐概览加载失败'
    }

    if (funRes.status === 'ok' && funRes.data) {
      funnel.value = funRes.data
    } else if (funRes.status === 'error' || funRes.status === 'timeout') {
      funnelErrorMsg.value = funRes.error?.message || '转化漏斗加载失败'
    }
  } finally {
    if (loadSeq === activeLoadSeq) {
      loading.value = false
      funnelLoading.value = false
    }
  }
}

watch(days, () => {
  void loadOverview()
})
onMounted(() => {
  void loadOverview()
})

const metrics = computed(() => overview.value?.metrics || {})
const trends = computed(
  () => overview.value?.trends || { labels: [], dates: [], requests: [], completed: [], withResults: [], failed: [] },
)

const dateRangeText = computed(() => {
  const dr = overview.value?.dateRange
  if (dr?.start && dr?.end) {
    return formatDateRange(dr.start, dr.end)
  }
  const dates = trends.value?.dates
  if (Array.isArray(dates) && dates.length > 0) {
    return formatDateRange(dates[0], dates[dates.length - 1])
  }
  return ''
})

const lastUpdatedText = computed(() => formatDateTime(overview.value?.updatedAt))

const trendSubtitle = computed(() => {
  const tz = overview.value?.timezone || 'Asia/Shanghai'
  return `统计口径：按推荐请求创建日期（${tz}）统计同群体执行结果`
})

const adaptedTrend = computed(() => adaptTrendData({
  labels: trends.value.labels || [],
  dates: trends.value.dates || [],
  dataStatus: overview.value?.dataStatus || 'ok',
  unavailableReason: overview.value?.unavailableReason || '',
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

const adaptedFunnel = computed(() => adaptFunnelData(funnel.value))

const zeroSummaryText = computed(() => `请求量：${formatNumber(metrics.value.requestCount ?? 0)}`)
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
          :disabled="loading"
          @click="loadOverview"
        >
          {{ loading ? '刷新中…' : '刷新' }}
        </button>
      </div>
    </div>

    <div
      v-if="errorMsg && !overview"
      class="error-banner"
    >
      <span>{{ errorMsg }}</span>
      <button
        type="button"
        @click="loadOverview"
      >
        重试
      </button>
    </div>

    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">AI 推荐请求量</div>
        <div class="kpi-value">{{ formatNumber(metrics.requestCount) }}</div>
        <div class="kpi-sub">近 {{ activeWindowDays }} 天持久化的 AI 请求数</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">推荐成功率</div>
        <div class="kpi-value">{{ formatRate(metrics.successRate) }}</div>
        <div class="kpi-sub">
          已完成 {{ formatNumber(metrics.completedCount) }} / 请求 {{ formatNumber(metrics.requestCount) }}
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">有结果请求占比</div>
        <div class="kpi-value">{{ formatRate(metrics.withResultsRate) }}</div>
        <div class="kpi-sub">至少返回 1 条卡片 / 已完成请求</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">请求点击率</div>
        <div class="kpi-value">{{ formatRate(metrics.requestClickRate) }}</div>
        <div class="kpi-sub">曝光点击率：{{ formatRate(metrics.impressionClickRate) }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">合作对接申请率</div>
        <div
          class="kpi-value"
          :class="{ muted: metrics.cooperationRate === null || metrics.cooperationRate === undefined }"
        >
          {{ formatRate(metrics.cooperationRate, { uncollected: metrics.cooperationRate === null || metrics.cooperationRate === undefined }) }}
        </div>
        <div class="kpi-sub">需归因闭环采集（Batch C）</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">P95 响应耗时</div>
        <div class="kpi-value">{{ formatMs(metrics.p95LatencyMs) }}</div>
        <div class="kpi-sub">平均耗时：{{ formatMs(metrics.avgLatencyMs) }}</div>
      </div>
    </section>

    <ChartPanel
      :title="`近 ${activeWindowDays} 日推荐趋势`"
      :subtitle="trendSubtitle"
      :date-range-text="dateRangeText"
    >
      <template #actions>
        <span
          v-if="overview?.dataQuality === 'inconsistent'"
          class="quality-badge"
        >
          数据一致性异常
        </span>
      </template>

      <TrendChart
        :adapted="adaptedTrend"
        :loading="loading"
        :error="errorMsg"
        :window-days="activeWindowDays"
        :date-range-text="dateRangeText"
        :last-updated-text="lastUpdatedText"
        :zero-summary-text="zeroSummaryText"
        empty-title="当前统计周期暂无推荐请求"
        empty-description="系统产生真实 AI 推荐请求后，将自动展示趋势数据。"
        @retry="loadOverview"
        @refresh="loadOverview"
      />
    </ChartPanel>

    <ChartPanel
      title="推荐转化漏斗（同口径请求群体）"
      subtitle="按同一推荐请求群体依次追踪转化与流失，未采集阶段不折算为 0% 转化率"
      :date-range-text="dateRangeText"
    >
      <FunnelChart
        :adapted="adaptedFunnel"
        :loading="funnelLoading"
        :error="funnelErrorMsg"
        :date-range-text="dateRangeText"
        @retry="loadOverview"
        @refresh="loadOverview"
      />
    </ChartPanel>

    <section class="panel runtime-bar">
      <div class="panel-head">
        <h2>AI 运行态快照</h2>
      </div>
      <div class="runtime-chips">
        <span
          class="r-chip"
          :class="overview?.runtime?.readiness?.aiChatReady ? 'ok' : 'warn'"
        >
          AI 对话就绪：{{ overview?.runtime?.readiness?.aiChatReady ? '是' : '未就绪' }}
        </span>
        <span
          class="r-chip"
          :class="overview?.runtime?.agentReachable ? 'ok' : 'warn'"
        >
          Agent 可达：{{ overview?.runtime?.agentReachable ? '正常' : '不可达' }}
        </span>
        <span
          class="r-chip"
          :class="overview?.runtime?.chatWorkerAlive ? 'ok' : 'warn'"
        >
          Chat Worker：{{ overview?.runtime?.chatWorkerAlive ? '存活' : '离线' }}
        </span>
        <span class="r-chip">可用执行槽位：{{ overview?.runtime?.executionSlotsAvailable ?? 0 }}</span>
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
  padding: 16px 18px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.kpi-label {
  margin-bottom: 8px;
  color: #64748b;
  font-size: 13px;
}

.kpi-value {
  margin-bottom: 6px;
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
  font-size: 13px;
  font-weight: 500;
}

.r-chip.ok { background: #ecfdf5; color: #059669; }
.r-chip.warn { background: #fffbeb; color: #d97706; }

@media (max-width: 1180px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
