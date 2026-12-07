<script setup>
import { computed } from 'vue'
import { CHART_DIMENSIONS } from '../../utils/charts/chartTheme.js'

const props = defineProps({
  title: {
    type: String,
    default: '当前统计周期暂无推荐请求',
  },
  description: {
    type: String,
    default: '系统产生真实业务数据后，将自动展示趋势变化。',
  },
  dateRangeText: {
    type: String,
    default: '',
  },
  zeroSummaryText: {
    type: String,
    default: '请求量：0',
  },
  showRefresh: {
    type: Boolean,
    default: false,
  },
  height: {
    type: [Number, String],
    default: CHART_DIMENSIONS.emptyHeight,
  },
})

const emit = defineEmits(['refresh'])

const boxStyle = computed(() => ({
  minHeight: typeof props.height === 'number' ? `${props.height}px` : props.height,
}))
</script>

<template>
  <div
    class="ns-chart-empty"
    :style="boxStyle"
  >
    <svg
      class="ns-chart-empty__illustration"
      width="84"
      height="54"
      viewBox="0 0 84 54"
      fill="none"
      aria-hidden="true"
    >
      <rect x="4" y="6" width="76" height="42" rx="8" fill="#F4F8FF" stroke="#DCE8FB" />
      <line x1="12" y1="36" x2="72" y2="36" stroke="#D5E4FA" stroke-width="1.5" stroke-linecap="round" />
      <path
        d="M14 32 L28 24 L42 28 L56 17 L70 21"
        stroke="#A3BFDF"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        stroke-dasharray="3 3"
      />
      <circle cx="28" cy="24" r="2.5" fill="#A3BFDF" />
      <circle cx="56" cy="17" r="2.5" fill="#A3BFDF" />
    </svg>

    <div class="ns-chart-empty__title">{{ title }}</div>
    <p class="ns-chart-empty__desc">{{ description }}</p>

    <div class="ns-chart-empty__meta">
      <span v-if="dateRangeText" class="ns-chart-empty__pill">{{ dateRangeText }}</span>
      <span v-if="zeroSummaryText" class="ns-chart-empty__pill">{{ zeroSummaryText }}</span>
      <button
        v-if="showRefresh"
        type="button"
        class="ns-chart-empty__refresh"
        @click="emit('refresh')"
      >
        刷新数据
      </button>
    </div>
  </div>
</template>

<style scoped>
.ns-chart-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  border-radius: 12px;
  border: 1px dashed #d5e4fa;
  background: linear-gradient(180deg, #fafcff 0%, #f4f8ff 100%);
  text-align: center;
}

.ns-chart-empty__illustration {
  margin-bottom: 10px;
}

.ns-chart-empty__title {
  font-size: 14px;
  font-weight: 600;
  color: #101d3b;
}

.ns-chart-empty__desc {
  margin: 5px 0 12px;
  max-width: 420px;
  font-size: 12.5px;
  line-height: 1.5;
  color: #64748b;
}

.ns-chart-empty__meta {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
}

.ns-chart-empty__pill {
  padding: 3px 10px;
  border-radius: 999px;
  background: #eaf2fe;
  color: #3b5279;
  font-size: 12px;
}

.ns-chart-empty__refresh {
  padding: 3px 12px;
  border-radius: 999px;
  border: 1px solid #bfd4f2;
  background: #ffffff;
  color: #255385;
  font-size: 12px;
}

.ns-chart-empty__refresh:hover {
  background: #f0f6ff;
}
</style>
