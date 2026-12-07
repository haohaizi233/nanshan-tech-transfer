import { getCurrentInstance, onBeforeUnmount, ref } from 'vue'
import { getSessionGeneration } from '../api/client.js'
import { authorizationEpoch } from '../utils/adminAccess.js'

/**
 * 表单按需选项加载状态机：
 * status: 'idle' | 'loading' | 'ready' | 'stale' | 'failed'
 * - 只有真实加载成功才进入 ready；失败进入 failed 并允许 retry()
 * - 并发打开共享同一在途请求
 * - 监听缓存失效/会话切换事件，自动标记 stale 或重置
 * - 请求代次与关闭/卸载隔离，避免旧请求污染新表单
 */
export function useFormOptionsLoader({ loader, invalidateTags = [] } = {}) {
  const status = ref('idle')
  const error = ref('')
  const loadedAt = ref(0)

  const tagSet = new Set(Array.isArray(invalidateTags) ? invalidateTags : [invalidateTags])
  let inflightPromise = null
  let generation = 0
  let disposed = false

  async function ensureLoaded({ force = false } = {}) {
    if (disposed) return false
    if (!force && status.value === 'ready') return true
    if (!force && inflightPromise) return inflightPromise

    const reqGen = ++generation
    const startSessionGen = getSessionGeneration()
    const startAuthzEpoch = authorizationEpoch.value
    status.value = 'loading'
    error.value = ''

    const promise = (async () => {
      try {
        await loader()
        if (
          disposed ||
          reqGen !== generation ||
          startSessionGen !== getSessionGeneration() ||
          startAuthzEpoch !== authorizationEpoch.value
        ) {
          return false
        }
        status.value = 'ready'
        loadedAt.value = Date.now()
        return true
      } catch (err) {
        if (!disposed && reqGen === generation) {
          status.value = 'failed'
          error.value = err?.message || '表单选项加载失败，请重试'
        }
        return false
      } finally {
        if (inflightPromise === promise) {
          inflightPromise = null
        }
      }
    })()

    inflightPromise = promise
    return promise
  }

  function retry() {
    return ensureLoaded({ force: true })
  }

  function markStale() {
    if (status.value === 'ready' || status.value === 'loading') {
      generation += 1
      inflightPromise = null
      status.value = 'stale'
    }
  }

  function reset() {
    generation += 1
    inflightPromise = null
    status.value = 'idle'
    error.value = ''
    loadedAt.value = 0
  }

  function onCacheInvalidated(event) {
    const tags = event?.detail?.tags
    if (!Array.isArray(tags) || tags.length === 0 || tags.some((t) => tagSet.has(t))) {
      markStale()
    }
  }

  function onSecurityReset() {
    reset()
  }

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('nanshan-admin-cache-invalidated', onCacheInvalidated)
    window.addEventListener('nanshan-admin-session-cleared', onSecurityReset)
    window.addEventListener('nanshan-admin-session-changed', onSecurityReset)
    window.addEventListener('nanshan-admin-authz-changed', onSecurityReset)
  }

  function dispose() {
    disposed = true
    generation += 1
    inflightPromise = null
    if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
      window.removeEventListener('nanshan-admin-cache-invalidated', onCacheInvalidated)
      window.removeEventListener('nanshan-admin-session-cleared', onSecurityReset)
      window.removeEventListener('nanshan-admin-session-changed', onSecurityReset)
      window.removeEventListener('nanshan-admin-authz-changed', onSecurityReset)
    }
  }

  if (typeof getCurrentInstance === 'function' && getCurrentInstance()) {
    onBeforeUnmount(dispose)
  }

  return {
    status,
    error,
    loadedAt,
    ensureLoaded,
    retry,
    markStale,
    reset,
    dispose,
  }
}
