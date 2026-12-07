// 后台性能观测模块：仅在开发环境或显式开启 ?perf=1 / localStorage.nanshan_perf_debug=1 时记录详细信息
// 严禁记录 Token、密码或敏感业务正文。

const counters = {
  smartTableLayouts: 0,
  graphRenders: 0,
  navCommits: 0,
}

const navMarks = new Map()
const recentMeasures = []
const longTasks = []
let longTaskStarted = false

export function isPerfDiagnosticsEnabled() {
  if (typeof window === 'undefined') return false
  if (import.meta?.env?.DEV) return true
  if (window.location?.search?.includes('perf=1')) return true
  try {
    return window.localStorage?.getItem('nanshan_perf_debug') === '1'
  } catch {
    return false
  }
}

export function ensureLongTaskObserver() {
  if (longTaskStarted || !isPerfDiagnosticsEnabled()) return
  if (typeof PerformanceObserver === 'undefined') return
  longTaskStarted = true
  try {
    const observer = new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (longTasks.length >= 100) longTasks.shift()
        longTasks.push({
          duration: Number(entry.duration.toFixed(2)),
          startTime: Number(entry.startTime.toFixed(2)),
        })
      }
    })
    observer.observe({ type: 'longtask', buffered: true })
  } catch {
    // 浏览器不支持 longtask 时静默跳过
  }
}

export function markNavStart(navId, targetPath) {
  if (!isPerfDiagnosticsEnabled() || typeof performance === 'undefined') return
  ensureLongTaskObserver()
  const markName = `ns-nav-start-${navId}`
  performance.mark(markName)
  navMarks.set(navId, { markName, path: String(targetPath || '').split('?')[0] })
}

export function markNavCommit(navId, committedPath) {
  counters.navCommits += 1
  if (!isPerfDiagnosticsEnabled() || typeof performance === 'undefined') return
  const info = navMarks.get(navId)
  if (!info) return
  navMarks.delete(navId)
  const endName = `ns-nav-end-${navId}`
  const measureName = `ns-nav-${navId}`
  performance.mark(endName)
  try {
    performance.measure(measureName, info.markName, endName)
    const entries = performance.getEntriesByName(measureName)
    const last = entries[entries.length - 1]
    if (last) {
      if (recentMeasures.length >= 100) recentMeasures.shift()
      recentMeasures.push({
        navId,
        path: String(committedPath || info.path).split('?')[0],
        durationMs: Number(last.duration.toFixed(2)),
      })
    }
  } catch {
    // ignore missing mark
  }
}

export function recordSmartTableLayout() {
  counters.smartTableLayouts += 1
}

export function recordGraphRender() {
  counters.graphRenders += 1
}

export function getPerfSnapshot() {
  return {
    enabled: isPerfDiagnosticsEnabled(),
    counters: { ...counters },
    recentMeasures: [...recentMeasures],
    longTasks: [...longTasks],
  }
}

if (typeof window !== 'undefined' && isPerfDiagnosticsEnabled()) {
  window.__NANSHAN_PERF__ = {
    getSnapshot: getPerfSnapshot,
  }
}
