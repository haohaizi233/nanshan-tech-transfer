/**
 * Apache ECharts 按需注册表（Batch A2）。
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

export function registerChartInstance(instance) {
  if (instance) {
    activeInstances.add(instance)
    syncGlobalInstanceMetric()
  }
}

export function unregisterChartInstance(instance) {
  if (instance) {
    activeInstances.delete(instance)
    syncGlobalInstanceMetric()
  }
}

export function getActiveChartCount() {
  return activeInstances.size
}

function syncGlobalInstanceMetric() {
  if (typeof window !== 'undefined') {
    window.__NANSHAN_CHART_INSTANCES__ = activeInstances.size
  }
}

export { echarts }
