/**
 * Apache ECharts 按需注册表（Batch A2 / G1）。
 * 仅注册当前后台统计图表实际使用的折线图与基础组件，禁止全量引入。
 */

import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  LineChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  CanvasRenderer,
])

const activeInstances = new Set()
const cachedInstances = new Set()
let activeObservers = 0
let totalInits = 0
let totalDisposes = 0

function syncGlobalInstanceMetric() {
  if (typeof window !== 'undefined') {
    window.__NANSHAN_CHART_INSTANCES__ = activeInstances.size
    window.__NANSHAN_CHART_METRICS__ = {
      activeInstances: activeInstances.size,
      cachedInstances: cachedInstances.size,
      activeObservers,
      totalInits,
      totalDisposes,
    }
  }
}

export function registerChartInstance(instance) {
  if (instance) {
    const isNew = !activeInstances.has(instance) && !cachedInstances.has(instance)
    cachedInstances.delete(instance)
    activeInstances.add(instance)
    if (isNew) {
      totalInits += 1
    }
    syncGlobalInstanceMetric()
  }
}

export function cacheChartInstance(instance) {
  if (instance && activeInstances.has(instance)) {
    activeInstances.delete(instance)
    cachedInstances.add(instance)
    syncGlobalInstanceMetric()
  }
}

export function unregisterChartInstance(instance) {
  if (instance) {
    const existed = activeInstances.delete(instance) || cachedInstances.delete(instance)
    if (existed) {
      totalDisposes += 1
    }
    syncGlobalInstanceMetric()
  }
}

export function trackObserverDelta(delta) {
  activeObservers = Math.max(0, activeObservers + delta)
  syncGlobalInstanceMetric()
}

export function getActiveChartCount() {
  return activeInstances.size
}

export function getChartRegistryMetrics() {
  return {
    activeInstances: activeInstances.size,
    cachedInstances: cachedInstances.size,
    activeObservers,
    totalInits,
    totalDisposes,
  }
}

export { echarts }
