import {
  markRaw,
  nextTick,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  shallowRef,
  watch,
} from 'vue'
import {
  cacheChartInstance,
  echarts,
  registerChartInstance,
  trackObserverDelta,
  unregisterChartInstance,
} from '../utils/charts/chartRegistry.js'

/**
 * 统一 ECharts 实例生命周期与自适应管理 composable（Batch G1 / G2）。
 * - 使用 shallowRef + markRaw，避免 Vue 递归代理图表实例
 * - 仅在容器具备有效宽高且页面激活时初始化/resize
 * - 在同维度刷新与图例筛选时保留用户当前 dataZoom 区间，避免视角被重置
 */
export function useChart(containerRef, optionSource, { autoresize = true } = {}) {
  const instanceRef = shallowRef(null)
  let resizeObserver = null
  let rafId = null
  let disposed = false
  let isDeactivated = false
  let sidebarListenerAttached = false
  let lastCategoryCount = null

  function prefersReducedMotion() {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return false
    }
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  }

  function hasValidSize(el) {
    return Boolean(el && el.clientWidth > 0 && el.clientHeight > 0)
  }

  function ensureInstance() {
    if (disposed || isDeactivated) return null
    const el = containerRef.value
    if (!hasValidSize(el)) return null

    if (!instanceRef.value || instanceRef.value.isDisposed?.()) {
      const existing = echarts.getInstanceByDom(el)
      const chart = existing && !existing.isDisposed?.()
        ? existing
        : echarts.init(el, undefined, { renderer: 'canvas' })
      instanceRef.value = markRaw(chart)
      el.__nanshanChart__ = chart
      registerChartInstance(chart)
    } else {
      registerChartInstance(instanceRef.value)
    }
    return instanceRef.value
  }

  function mergePreservedDataZoom(chart, opt) {
    const nextLen = Array.isArray(opt?.xAxis?.data) ? opt.xAxis.data.length : null
    const sameAxisLen = nextLen !== null && lastCategoryCount !== null && nextLen === lastCategoryCount
    lastCategoryCount = nextLen

    if (!sameAxisLen || !Array.isArray(opt?.dataZoom) || opt.dataZoom.length === 0) {
      return opt
    }
    const currentOpt = chart.getOption?.()
    const prevZoom = Array.isArray(currentOpt?.dataZoom) ? currentOpt.dataZoom[0] : null
    if (!prevZoom || typeof prevZoom.start !== 'number' || typeof prevZoom.end !== 'number') {
      return opt
    }
    if (prevZoom.start === 0 && prevZoom.end === 100) {
      return opt
    }
    return {
      ...opt,
      dataZoom: opt.dataZoom.map((dz) => ({
        ...dz,
        start: prevZoom.start,
        end: prevZoom.end,
      })),
    }
  }

  function applyOption(opt) {
    if (disposed || isDeactivated || !opt) return
    const chart = ensureInstance()
    if (!chart) return
    const finalOpt = mergePreservedDataZoom(chart, opt)
    chart.setOption(finalOpt, { notMerge: true, lazyUpdate: true })
  }

  function performResize() {
    rafId = null
    if (disposed || isDeactivated) return
    if (typeof document !== 'undefined' && document.documentElement?.dataset?.sidebarAnimating === '1') {
      return
    }
    const el = containerRef.value
    if (!hasValidSize(el)) return

    if (!instanceRef.value || instanceRef.value.isDisposed?.()) {
      const opt = typeof optionSource === 'function' ? optionSource() : optionSource?.value
      if (opt) applyOption(opt)
      return
    }

    instanceRef.value.resize({
      animation: { duration: 0 },
    })
  }

  function scheduleResize() {
    if (disposed || isDeactivated || !autoresize) return
    if (typeof requestAnimationFrame !== 'function') {
      performResize()
      return
    }
    if (rafId !== null) {
      cancelAnimationFrame(rafId)
    }
    rafId = requestAnimationFrame(performResize)
  }

  function onSidebarSettled() {
    scheduleResize()
  }

  function attachObservers() {
    const el = containerRef.value
    if (autoresize && el && typeof ResizeObserver === 'function' && !resizeObserver) {
      resizeObserver = new ResizeObserver(() => {
        scheduleResize()
      })
      resizeObserver.observe(el)
      trackObserverDelta(1)
    }
    if (autoresize && typeof window !== 'undefined' && !sidebarListenerAttached) {
      sidebarListenerAttached = true
      window.addEventListener('nanshan-sidebar-settled', onSidebarSettled)
    }
  }

  function detachObservers() {
    if (rafId !== null && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(rafId)
      rafId = null
    }
    if (resizeObserver) {
      resizeObserver.disconnect()
      resizeObserver = null
      trackObserverDelta(-1)
    }
    if (sidebarListenerAttached && typeof window !== 'undefined') {
      sidebarListenerAttached = false
      window.removeEventListener('nanshan-sidebar-settled', onSidebarSettled)
    }
  }

  function disposeInstance() {
    const chart = instanceRef.value
    const el = containerRef.value
    if (el && el.__nanshanChart__) {
      delete el.__nanshanChart__
    }
    if (chart) {
      unregisterChartInstance(chart)
      if (!chart.isDisposed?.()) {
        chart.dispose()
      }
      instanceRef.value = null
    }
    lastCategoryCount = null
  }

  watch(
    optionSource,
    (nextOpt) => {
      if (!nextOpt || disposed || isDeactivated) return
      void nextTick(() => {
        applyOption(nextOpt)
      })
    },
    { flush: 'post' },
  )

  onMounted(() => {
    disposed = false
    isDeactivated = false
    attachObservers()
    void nextTick(() => {
      const opt = typeof optionSource === 'function' ? optionSource() : optionSource?.value
      if (opt) applyOption(opt)
    })
  })

  onActivated(() => {
    isDeactivated = false
    if (instanceRef.value && !instanceRef.value.isDisposed?.()) {
      registerChartInstance(instanceRef.value)
    }
    attachObservers()
    void nextTick(() => {
      scheduleResize()
      const opt = typeof optionSource === 'function' ? optionSource() : optionSource?.value
      if (opt) applyOption(opt)
    })
  })

  onDeactivated(() => {
    isDeactivated = true
    detachObservers()
    if (instanceRef.value && !instanceRef.value.isDisposed?.()) {
      cacheChartInstance(instanceRef.value)
    }
  })

  onBeforeUnmount(() => {
    disposed = true
    detachObservers()
    disposeInstance()
  })

  return {
    chart: instanceRef,
    prefersReducedMotion,
    resize: scheduleResize,
    dispose: disposeInstance,
  }
}
