<script setup>
import { computed } from 'vue'
import ChartEmpty from './ChartEmpty.vue'
import ChartError from './ChartError.vue'
import ChartSkeleton from './ChartSkeleton.vue'
import { CHART_STATES } from '../../utils/charts/chartDataAdapter.js'
import { formatNumber, formatRate } from '../../utils/charts/chartFormatters.js'

const props = defineProps({
  adapted: {
    type: Object,
    required: true,
  },
  loading: {
    type: Boolean,
    default: false,
  },
  error: {
    type: String,
    default: '',
  },
  dateRangeText: {
    type: String,
    default: '',
  },
})

const emit = defineEmits(['retry', 'refresh'])

const stages = computed(() => props.adapted?.stages || [])
const hasStages = computed(() => stages.value.length > 0)
const isInitialLoading = computed(() => props.loading && !hasStages.value)
const isError = computed(
  () => !isInitialLoading.value && (Boolean(props.error) || props.adapted?.state === CHART_STATES.ERROR),
)
</script>

<template>
  <div class="ns-funnel">
    <ChartSkeleton
      v-if="isInitialLoading"
      :height="210"
    />

    <ChartError
      v-else-if="isError"
      title="转化漏斗数据暂不可用"
      :message="error || '转化漏斗统计服务异常，请稍后重试。'"
      :height="190"
      @retry="emit('retry')"
    />

    <ChartEmpty
      v-else-if="adapted?.state === CHART_STATES.EMPTY || !hasStages"
      title="当前统计周期暂无推荐转化样本"
      description="发起推荐请求后，将按同一请求群体追踪从推荐返回、曝光、点击到合作归因的完整转化链路。"
      :date-range-text="dateRangeText"
      zero-summary-text="发起推荐：0"
      :show-refresh="true"
      :height="190"
      @refresh="emit('refresh')"
    />

    <div
      v-else
      class="ns-funnel__body"
    >
      <div class="ns-funnel__stages">
        <div
          v-for="stage in stages"
          :key="stage.key"
          class="ns-funnel__row"
        >
          <div class="ns-funnel__label-col">
            <span class="ns-funnel__stage-name">{{ stage.label }}</span>
            <span class="ns-funnel__stage-count">
              {{ stage.collected ? `${formatNumber(stage.count)} 次` : '尚未采集' }}
            </span>
          </div>

          <div class="ns-funnel__bar-col">
            <div class="ns-funnel__track">
              <div
                v-if="stage.collected"
                class="ns-funnel__fill"
                :style="{
                  width: `${stage.barWidthPct}%`,
                  background: stage.color,
                }"
              ></div>
              <div
                v-else
                class="ns-funnel__uncollected-bar"
              >
                尚未采集
              </div>
            </div>
          </div>

          <div class="ns-funnel__rate-col">
            <template v-if="stage.isFirst">
              <span class="ns-funnel__rate-pill is-base">基准群体</span>
            </template>
            <template v-else-if="!stage.collected">
              <span class="ns-funnel__rate-pill is-muted">尚未采集</span>
            </template>
            <template v-else-if="stage.conversionFromPrev === null">
              <span class="ns-funnel__rate-pill is-muted">转化率：不可计算</span>
            </template>
            <template v-else>
              <span class="ns-funnel__rate-pill">
                转化 {{ formatRate(stage.conversionFromPrev) }}
              </span>
              <span class="ns-funnel__drop">
                流失 {{ formatRate(stage.dropOffFromPrev) }}
              </span>
            </template>
          </div>
        </div>
      </div>

      <div
        v-if="adapted.rawCounts"
        class="ns-funnel__raw"
      >
        <span class="ns-funnel__raw-title">
          独立行为事件量（{{ adapted.attributionWindowDays }} 天归因窗口，与同口径群体漏斗分开统计）：
        </span>
        <span class="ns-funnel__raw-chip">
          曝光 {{ formatNumber(adapted.rawCounts.impressions) }}
        </span>
        <span class="ns-funnel__raw-chip">
          点击 {{ formatNumber(adapted.rawCounts.clicks) }}
        </span>
        <span class="ns-funnel__raw-chip">
          合作归因 {{ formatNumber(adapted.rawCounts.cooperations) }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.ns-funnel {
  width: 100%;
}

.ns-funnel__stages {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ns-funnel__row {
  display: grid;
  grid-template-columns: 168px minmax(0, 1fr) 176px;
  align-items: center;
  gap: 14px;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid #edf3fc;
  background: #f9fbff;
}

.ns-funnel__label-col {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.ns-funnel__stage-name {
  font-size: 13px;
  font-weight: 500;
  color: #1e293b;
}

.ns-funnel__stage-count {
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: #101d3b;
}

.ns-funnel__bar-col {
  min-width: 0;
}

.ns-funnel__track {
  position: relative;
  height: 22px;
  border-radius: 999px;
  background: #eaf2fe;
  overflow: hidden;
}

.ns-funnel__fill {
  height: 100%;
  border-radius: 999px;
  transition: width 0.28s ease;
}

.ns-funnel__uncollected-bar {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  font-size: 11.5px;
  color: #64748b;
  background: repeating-linear-gradient(
    -45deg,
    #f1f5f9,
    #f1f5f9 8px,
    #e2e8f0 8px,
    #e2e8f0 16px
  );
}

.ns-funnel__rate-col {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 6px;
}

.ns-funnel__rate-pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: #eaf2fe;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.ns-funnel__rate-pill.is-base {
  background: #e0ecff;
  color: #1e40af;
}

.ns-funnel__rate-pill.is-muted {
  background: #f1f5f9;
  color: #64748b;
}

.ns-funnel__drop {
  font-size: 11.5px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}

.ns-funnel__raw {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #edf3fc;
  font-size: 12px;
  color: #64748b;
}

.ns-funnel__raw-title {
  color: #475569;
}

.ns-funnel__raw-chip {
  padding: 2px 9px;
  border-radius: 999px;
  background: #f1f6fe;
  color: #1e3a5f;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 900px) {
  .ns-funnel__row {
    grid-template-columns: 1fr;
    gap: 8px;
  }

  .ns-funnel__rate-col {
    justify-content: flex-start;
  }
}

@media (prefers-reduced-motion: reduce) {
  .ns-funnel__fill {
    transition: none;
  }
}
</style>
