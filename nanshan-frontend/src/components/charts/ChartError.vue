<script setup>
import { computed } from 'vue'
import { CHART_DIMENSIONS } from '../../utils/charts/chartTheme.js'

const props = defineProps({
  title: {
    type: String,
    default: '趋势数据加载失败',
  },
  message: {
    type: String,
    default: '',
  },
  compact: {
    type: Boolean,
    default: false,
  },
  height: {
    type: [Number, String],
    default: CHART_DIMENSIONS.emptyHeight,
  },
})

const emit = defineEmits(['retry'])

const boxStyle = computed(() => (props.compact
  ? {}
  : { minHeight: typeof props.height === 'number' ? `${props.height}px` : props.height }))
</script>

<template>
  <div
    class="ns-chart-error"
    :class="{ 'is-compact': compact }"
    :style="boxStyle"
    role="alert"
  >
    <div class="ns-chart-error__body">
      <div class="ns-chart-error__title">{{ title }}</div>
      <div
        v-if="message"
        class="ns-chart-error__msg"
      >
        {{ message }}
      </div>
    </div>
    <button
      type="button"
      class="ns-chart-error__btn"
      @click="emit('retry')"
    >
      重试
    </button>
  </div>
</template>

<style scoped>
.ns-chart-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 22px 16px;
  border-radius: 12px;
  border: 1px solid #fecdd3;
  background: #fff5f6;
  color: #be123c;
  text-align: center;
}

.ns-chart-error.is-compact {
  flex-direction: row;
  justify-content: space-between;
  padding: 8px 14px;
  margin-bottom: 10px;
  text-align: left;
}

.ns-chart-error__title {
  font-size: 13.5px;
  font-weight: 600;
}

.ns-chart-error__msg {
  margin-top: 3px;
  font-size: 12px;
  color: #9f1239;
}

.ns-chart-error__btn {
  padding: 5px 14px;
  border-radius: 8px;
  border: 1px solid #fda4af;
  background: #ffffff;
  color: #be123c;
  font-size: 12.5px;
  font-weight: 500;
  flex-shrink: 0;
}

.ns-chart-error__btn:hover {
  background: #ffe4e6;
}
</style>
