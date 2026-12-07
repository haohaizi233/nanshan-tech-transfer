<script setup>
import { computed, ref } from 'vue'
import BaseChart from './BaseChart.vue'
import ChartEmpty from './ChartEmpty.vue'
import ChartError from './ChartError.vue'
import ChartSkeleton from './ChartSkeleton.vue'
import { CHART_STATES } from '../../utils/charts/chartDataAdapter.js'
import { buildTrendOption } from '../../utils/charts/chartOptions.js'
import { CHART_DIMENSIONS } from '../../utils/charts/chartTheme.js'

const props = defineProps({
  adapted: {
    type: Object,
    required: true,
  },
  loading: {
    type: Boolean,
    default: false,
  },
  hasLoaded: {
    type: Boolean,
    default: true,
  },
  error: {
    type: String,
    default: '',
  },
  windowDays: {
    type: Number,
    default: 7,
  },
  height: {
    type: Number,
    default: CHART_DIMENSIONS.trendHeight,
  },
  dateRangeText: {
    type: String,
    default: '',
  },
  lastUpdatedText: {
    type: String,
    default: '',
  },
  emptyTitle: {
    type: String,
    default: '当前统计周期暂无推荐请求',
  },
  emptyDescription: {
    type: String,
    default: '系统产生真实业务数据后，将自动展示趋势变化。',
  },
  zeroSummaryText: {
    type: String,
    default: '请求量：0',
  },
  errorTitle: {
    type: String,
    default: '趋势数据加载失败',
  },
  showRefreshInEmpty: {
    type: Boolean,
    default: true,
  },
})

const emit = defineEmits(['retry', 'refresh'])

const hiddenKeys = ref(new Set())

const seriesList = computed(() => props.adapted?.series || [])

const visibleKeys = computed(() => {
  const set = new Set()
  for (const s of seriesList.value) {
    if (!hiddenKeys.value.has(s.key)) {
      set.add(s.key)
    }
  }
  return set
})

const allSeriesHidden = computed(
  () => seriesList.value.length > 0 && visibleKeys.value.size === 0,
)

const hasRenderableSeries = computed(
  () => seriesList.value.length > 0 && (props.adapted?.state === CHART_STATES.SUCCESS || props.adapted?.state === CHART_STATES.PARTIAL),
)

const isInitialLoading = computed(
  () => props.loading && !hasRenderableSeries.value && (!props.hasLoaded || props.adapted?.state === CHART_STATES.IDLE || props.adapted?.state !== CHART_STATES.EMPTY),
)

const isHardError = computed(
  () => !isInitialLoading.value && !hasRenderableSeries.value && (Boolean(props.error) || props.adapted?.state === CHART_STATES.ERROR),
)

const isStaleRefreshError = computed(
  () => Boolean(props.error) && hasRenderableSeries.value,
)

const hasQualityAnomaly = computed(
  () => props.adapted?.dataQuality === 'inconsistent' || Boolean(props.adapted?.hasInvalidValues),
)

const toggleSeries = (key) => {
  const next = new Set(hiddenKeys.value)
  if (next.has(key)) {
    next.delete(key)
  } else {
    next.add(key)
  }
  hiddenKeys.value = next
}

const restoreAllSeries = () => {
  hiddenKeys.value = new Set()
}

const reducedMotion = computed(() => (
  typeof window !== 'undefined'
  && typeof window.matchMedia === 'function'
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches
))

const chartOption = computed(() => {
  if (!hasRenderableSeries.value || allSeriesHidden.value) return null
  return buildTrendOption({
    labels: props.adapted.labels,
    dates: props.adapted.dates,
    series: seriesList.value,
    visibleKeys: visibleKeys.value,
    windowDays: props.windowDays,
    reducedMotion: reducedMotion.value,
  })
})
</script>

<template>
  <div class="ns-trend-chart">
    <ChartSkeleton
      v-if="isInitialLoading"
      :height="height"
    />

    <ChartError
      v-else-if="isHardError"
      :title="errorTitle"
      :message="error || adapted?.errorMessage"
      :height="height"
      @retry="emit('retry')"
    />

    <ChartEmpty
      v-else-if="adapted?.state === CHART_STATES.EMPTY"
      :title="emptyTitle"
      :description="emptyDescription"
      :date-range-text="dateRangeText"
      :zero-summary-text="zeroSummaryText"
      :show-refresh="showRefreshInEmpty"
      :height="Math.min(height, 220)"
      @refresh="emit('refresh')"
    />

    <div
      v-else
      class="ns-trend-chart__content"
    >
      <ChartError
        v-if="isStaleRefreshError"
        compact
        title="刷新失败，当前展示上次成功数据"
        :message="lastUpdatedText ? `上次成功更新：${lastUpdatedText} · ${error}` : error"
        @retry="emit('retry')"
      />

      <div
        v-else-if="hasQualityAnomaly"
        class="ns-trend-chart__notice"
      >
        检测到部分统计数值异常或口径不一致，已如实保留缺失标记，未自动补零或篡改。
      </div>

      <div
        v-else-if="adapted?.state === CHART_STATES.PARTIAL"
        class="ns-trend-chart__notice"
      >
        部分时段或指标暂未采集/缺失，已按空值断开展示，未自动补零。
      </div>

      <div
        v-if="seriesList.length"
        class="ns-trend-chart__legend"
        role="group"
        aria-label="趋势系列筛选"
      >
        <button
          v-for="item in seriesList"
          :key="item.key"
          type="button"
          class="ns-legend-pill"
          :class="{ 'is-hidden': hiddenKeys.has(item.key) }"
          :aria-pressed="!hiddenKeys.has(item.key)"
          @click="toggleSeries(item.key)"
        >
          <span
            class="ns-legend-pill__marker"
            :class="{ 'is-dashed': item.dashed }"
            :style="{ '--series-color': item.color }"
          ></span>
          <span>{{ item.name }}</span>
        </button>
      </div>

      <div
        v-if="allSeriesHidden"
        class="ns-trend-chart__unselected"
        :style="{ height: `${height}px` }"
      >
        <p>当前未选择显示的数据系列</p>
        <button
          type="button"
          class="ns-trend-chart__restore"
          @click="restoreAllSeries"
        >
          恢复显示全部系列
        </button>
      </div>

      <BaseChart
        v-else
        :option="chartOption"
        :height="height"
      />
    </div>
  </div>
</template>

<style scoped>
.ns-trend-chart {
  width: 100%;
  min-width: 0;
}

.ns-trend-chart__notice {
  margin-bottom: 10px;
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #fde68a;
  background: #fffbeb;
  color: #92400e;
  font-size: 12px;
}

.ns-trend-chart__legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.ns-legend-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid #dce8fb;
  background: #f8fbff;
  color: #1e293b;
  font-size: 12.5px;
  line-height: 1.4;
  transition: background-color 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
}

.ns-legend-pill:hover {
  border-color: #9fc4f8;
  background: #eef5ff;
}

.ns-legend-pill.is-hidden {
  opacity: 0.48;
  background: #f8fafc;
  border-color: #e2e8f0;
  color: #64748b;
  text-decoration: line-through;
}

.ns-legend-pill__marker {
  width: 12px;
  height: 3px;
  border-radius: 999px;
  background: var(--series-color, #2f80f7);
}

.ns-legend-pill__marker.is-dashed {
  background: repeating-linear-gradient(
    90deg,
    var(--series-color, #ef4444) 0 4px,
    transparent 4px 7px
  );
}

.ns-trend-chart__unselected {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  border-radius: 12px;
  border: 1px dashed #d5e4fa;
  background: #f8fbff;
  color: #475569;
  font-size: 13px;
}

.ns-trend-chart__unselected p {
  margin: 0;
}

.ns-trend-chart__restore {
  padding: 5px 14px;
  border-radius: 8px;
  border: 1px solid #bfd4f2;
  background: #ffffff;
  color: #1d6ff2;
  font-size: 12.5px;
}

.ns-trend-chart__restore:hover {
  background: #eef5ff;
}
</style>
