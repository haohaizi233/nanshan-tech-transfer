<script setup>
import { computed } from 'vue'
import { CHART_DIMENSIONS } from '../../utils/charts/chartTheme.js'

const props = defineProps({
  height: {
    type: [Number, String],
    default: CHART_DIMENSIONS.trendHeight,
  },
})

const boxStyle = computed(() => ({
  height: typeof props.height === 'number' ? `${props.height}px` : props.height,
}))
</script>

<template>
  <div
    class="ns-chart-skeleton"
    :style="boxStyle"
    role="status"
    aria-label="图表数据加载中"
  >
    <div class="ns-chart-skeleton__grid">
      <span class="ns-chart-skeleton__line"></span>
      <span class="ns-chart-skeleton__line"></span>
      <span class="ns-chart-skeleton__line"></span>
      <span class="ns-chart-skeleton__line"></span>
    </div>
    <div class="ns-chart-skeleton__bars">
      <span class="ns-chart-skeleton__bar h1"></span>
      <span class="ns-chart-skeleton__bar h2"></span>
      <span class="ns-chart-skeleton__bar h3"></span>
      <span class="ns-chart-skeleton__bar h4"></span>
      <span class="ns-chart-skeleton__bar h5"></span>
      <span class="ns-chart-skeleton__bar h6"></span>
      <span class="ns-chart-skeleton__bar h7"></span>
    </div>
    <div class="ns-chart-skeleton__caption">正在加载统计趋势…</div>
  </div>
</template>

<style scoped>
.ns-chart-skeleton {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 20px 18px 24px;
  border-radius: 12px;
  border: 1px solid #edf3fc;
  background: linear-gradient(180deg, #fafcff 0%, #f4f8ff 100%);
  overflow: hidden;
}

.ns-chart-skeleton__grid {
  position: absolute;
  inset: 22px 18px 42px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  pointer-events: none;
}

.ns-chart-skeleton__line {
  height: 1px;
  background: #e5edf7;
}

.ns-chart-skeleton__bars {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  align-items: end;
  gap: 18px;
  height: 62%;
  padding: 0 14px;
}

.ns-chart-skeleton__bar {
  border-radius: 6px 6px 2px 2px;
  background: linear-gradient(90deg, #e5effd 25%, #d6e6fc 50%, #e5effd 75%);
  background-size: 200% 100%;
  animation: ns-shimmer 1.4s ease-in-out infinite;
}

.ns-chart-skeleton__bar.h1 { height: 42%; }
.ns-chart-skeleton__bar.h2 { height: 68%; }
.ns-chart-skeleton__bar.h3 { height: 52%; }
.ns-chart-skeleton__bar.h4 { height: 82%; }
.ns-chart-skeleton__bar.h5 { height: 61%; }
.ns-chart-skeleton__bar.h6 { height: 74%; }
.ns-chart-skeleton__bar.h7 { height: 48%; }

.ns-chart-skeleton__caption {
  margin-top: 12px;
  text-align: center;
  font-size: 12px;
  color: #64748b;
}

@keyframes ns-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

@media (prefers-reduced-motion: reduce) {
  .ns-chart-skeleton__bar {
    animation: none;
    background: #e3edfc;
  }
}
</style>
