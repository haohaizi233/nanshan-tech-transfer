import { computed, onBeforeUnmount, ref, watch } from 'vue'

/**
 * 统一的原生全屏状态管理。
 *
 * 约束：
 * - `isFullscreen` 只表示真实浏览器全屏状态（单一数据源：document.fullscreenElement）；
 * - 监听 fullscreenchange / fullscreenerror，Esc 退出、浏览器强制退出均能同步；
 * - 不吞掉无法进入全屏的异常（error.value 给出可展示的中文说明）；
 * - 页面卸载 / KeepAlive 停用时清理监听并合理退出工作台全屏。
 */
export function useGraphFullscreen(targetRef, { onChange } = {}) {
  const isFullscreen = ref(false)
  const isSupported = typeof document !== 'undefined' && typeof document.exitFullscreen === 'function'
  const error = ref('')
  let disposed = false

  function currentElement() {
    return targetRef?.value || null
  }

  function syncFromDocument() {
    if (disposed) return
    const el = currentElement()
    const active = Boolean(document.fullscreenElement && el && document.fullscreenElement === el)
    const changed = isFullscreen.value !== active
    isFullscreen.value = active
    if (changed && typeof onChange === 'function') {
      onChange(active)
    }
  }

  function onFullscreenChange() {
    syncFromDocument()
    if (!document.fullscreenElement) error.value = ''
  }

  function onFullscreenError() {
    error.value = '浏览器拒绝进入全屏，请检查全屏权限或浏览器设置'
    syncFromDocument()
  }

  if (typeof document !== 'undefined') {
    document.addEventListener('fullscreenchange', onFullscreenChange)
    document.addEventListener('fullscreenerror', onFullscreenError)
  }

  async function request() {
    error.value = ''
    const el = currentElement()
    if (!el) {
      error.value = '图谱工作台尚未就绪，无法进入全屏'
      return false
    }
    if (!isSupported || typeof el.requestFullscreen !== 'function') {
      error.value = '当前浏览器不支持全屏模式'
      return false
    }
    if (document.fullscreenElement === el) return true
    try {
      await el.requestFullscreen()
    } catch (err) {
      // 不吞掉异常：同步真实状态并给出可操作提示
      error.value = err?.name === 'NotAllowedError'
        ? '浏览器阻止了全屏请求，请用户手势内重试或检查全屏权限'
        : '进入全屏失败，请重试'
      syncFromDocument()
      return false
    }
    syncFromDocument()
    return isFullscreen.value
  }

  async function exit() {
    error.value = ''
    if (typeof document === 'undefined' || !document.fullscreenElement) {
      isFullscreen.value = false
      return true
    }
    try {
      await document.exitFullscreen()
    } catch {
      error.value = '退出全屏失败，请按 Esc 重试'
      syncFromDocument()
      return false
    }
    syncFromDocument()
    return !isFullscreen.value
  }

  async function toggle() {
    return isFullscreen.value ? exit() : request()
  }

  /** KeepAlive 停用 / 组件卸载：退出工作台全屏，避免离开页面后全屏残留 */
  function deactivate() {
    if (typeof document !== 'undefined' && document.fullscreenElement && document.fullscreenElement === currentElement()) {
      document.exitFullscreen?.().catch(() => {})
    }
    isFullscreen.value = false
  }

  function dispose() {
    if (disposed) return
    disposed = true
    deactivate()
    if (typeof document !== 'undefined') {
      document.removeEventListener('fullscreenchange', onFullscreenChange)
      document.removeEventListener('fullscreenerror', onFullscreenError)
    }
  }

  onBeforeUnmount(dispose)

  // 目标元素被卸载（如 v-show=false 之外的 v-if）时兜底退出
  watch(
    () => targetRef?.value,
    (el) => {
      if (!el && isFullscreen.value) deactivate()
    },
  )

  return {
    isFullscreen: computed(() => isFullscreen.value),
    isSupported: computed(() => isSupported),
    error: computed(() => error.value),
    request,
    exit,
    toggle,
    deactivate,
    dispose,
  }
}
