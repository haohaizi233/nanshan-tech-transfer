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
  echarts,
  registerChartInstance,
  unregisterChartInstance,
} from '../utils/charts/chartRegistry.js'

/**
 * 统一 ECharts 实例生命周期与自适应管理 composable（Batch H）。
 * - 使用 shallowRef + markRaw，避免 Vue 递归代理图表实例
 * - 仅在容器具备有效宽高时初始化，数据变更复用实例
 * - 通过 ResizeObserver + rAF 响应容器、侧边栏折叠与 KeepAlive 激活
 */
export function useChart(containerRef, optionSource, { autoresize = true } = {}) {
  const instanceRef = shallowRef(null)
  let resizeObserver = null
  let rafId = null
  let disposed = false
  let isDeactivated = false
  let sidebarListenerAttached = false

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
      const chart = existing && !existing.isDisposed?.() ? existing : echarts.init(el, undefined, { renderer: 'canvas' })
      instanceRef.value = markRaw(chart)
      registerChartInstance(chart)
    }
    return instanceRef.value
  }

  function applyOption(opt) {
    if (disposed || isDeactivated || !opt) return
    const chart = ensureInstance()
    if (!chart) return
    chart.setOption(opt, { notMerge: true, lazyUpdate: true })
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
    }
    if (sidebarListenerAttached && typeof window !== 'undefined') {
      sidebarListenerAttached = false
      window.removeEventListener('nanshan-sidebar-settled', onSidebarSettled)
    }
  }

  function disposeInstance() {
    const chart = instanceRef.value
    if (chart) {
      unregisterChartInstance(chart)
      if (!chart.isDisposed?.()) {
        chart.dispose()
      }
      instanceRef.value = null
    }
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
    attachObservers()
    void nextTick(() => {
      scheduleResize()
      const opt = typeof optionSource === 'function' ? optionSource() : optionSource?.value
      if (opt) applyOption(opt)
    })
  })

  onDeactivated(() => {
    isDeactivated = true
    if (rafId !== null && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(rafId)
      rafId = null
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
