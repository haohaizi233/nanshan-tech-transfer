<script setup>
import { computed, ref, toRef } from 'vue'
import { useChart } from '../../composables/useChart.js'
import { CHART_DIMENSIONS } from '../../utils/charts/chartTheme.js'

const props = defineProps({
  option: {
    type: Object,
    default: null,
  },
  height: {
    type: [Number, String],
    default: CHART_DIMENSIONS.trendHeight,
  },
  autoresize: {
    type: Boolean,
    default: true,
  },
})

const containerRef = ref(null)
const optionRef = toRef(props, 'option')

const { chart, resize } = useChart(containerRef, optionRef, {
  autoresize: props.autoresize,
})

const containerStyle = computed(() => ({
  height: typeof props.height === 'number' ? `${props.height}px` : props.height,
}))

defineExpose({
  resize,
  getChart: () => chart.value,
})
</script>

<template>
  <div
    ref="containerRef"
    class="ns-base-chart"
    :style="containerStyle"
  ></div>
</template>

<style scoped>
.ns-base-chart {
  width: 100%;
  min-width: 0;
  position: relative;
}
</style>
