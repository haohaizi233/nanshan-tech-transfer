import { getCurrentInstance, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { getSessionGeneration } from '../api/client.js'
import { authorizationEpoch } from '../utils/adminAccess.js'

/**
 * 统一后台 KeepAlive 页面生命周期治理：
 * - 首次挂载仅加载一次，紧随其后的首次 onActivated 不重复请求
 * - 重新激活时校验 TTL、精确失效标记与会话/权限代次：有效则秒级恢复，过期/失效则非阻塞后台刷新
 * - 停用时保存滚动位置、递增 activationGeneration、清理敏感/临时 UI 状态并中止页面专属读请求
 * - 卸载后禁止任何异步状态回写
 */
export function useAdminPageLifecycle({
  name = '',
  staleMs = 30_000,
  invalidateTags = [],
  onLoad,
  onRevalidate,
  onDeactivateCleanup,
  scrollSelector = '.admin-content',
} = {}) {
  const isActive = ref(true)
  const isDisposed = ref(false)
  const lastLoadedAt = ref(0)
  const activationGeneration = ref(0)
  const requestGeneration = ref(0)
  const needsRevalidate = ref(false)
  const cacheInvalidated = ref(false)

  const channelSeqs = new Map()
  const tagSet = new Set(Array.isArray(invalidateTags) ? invalidateTags : [invalidateTags])
  let mountedInCycle = false
  let initialActivationConsumed = false
  let lastSessionGen = getSessionGeneration()
  let lastAuthzEpoch = authorizationEpoch.value
  let savedScrollTop = 0

  function getScrollContainer() {
    if (typeof document === 'undefined') return null
    if (scrollSelector) {
      const el = document.querySelector(scrollSelector)
      if (el) return el
    }
    return document.scrollingElement || document.documentElement
  }

  function saveScroll() {
    if (typeof window === 'undefined') return
    const el = getScrollContainer()
    savedScrollTop = el && el.scrollHeight > el.clientHeight ? el.scrollTop : (window.scrollY || 0)
  }

  function restoreScroll() {
    if (typeof window === 'undefined') return
    const target = savedScrollTop
    const run = () => {
      if (!isActive.value || isDisposed.value) return
      const el = getScrollContainer()
      if (el && el.scrollHeight > el.clientHeight) {
        el.scrollTop = target
      } else if (typeof window.scrollTo === 'function') {
        window.scrollTo({ top: target, behavior: 'auto' })
      }
    }
    if (typeof nextTick === 'function') {
      void nextTick(run)
    } else {
      run()
    }
  }

  function beginRequest(channel = 'default') {
    const nextChannelSeq = (channelSeqs.get(channel) || 0) + 1
    channelSeqs.set(channel, nextChannelSeq)
    requestGeneration.value += 1
    return {
      channel,
      seq: nextChannelSeq,
      requestGen: requestGeneration.value,
      activationGen: activationGeneration.value,
      sessionGen: getSessionGeneration(),
      authzEpoch: authorizationEpoch.value,
    }
  }

  function isCurrentRequest(guard, { allowInactive = false } = {}) {
    if (!guard || isDisposed.value) return false
    if (!allowInactive && !isActive.value) return false
    if (guard.seq !== channelSeqs.get(guard.channel)) return false
    if (guard.sessionGen !== getSessionGeneration()) return false
    if (guard.authzEpoch !== authorizationEpoch.value) return false
    if (!allowInactive && guard.activationGen !== activationGeneration.value) return false
    return true
  }

  function invalidateAllChannels() {
    for (const [ch, seq] of channelSeqs.entries()) {
      channelSeqs.set(ch, seq + 1)
    }
  }

  function markLoaded() {
    if (isDisposed.value) return
    lastLoadedAt.value = Date.now()
    needsRevalidate.value = false
    cacheInvalidated.value = false
    lastSessionGen = getSessionGeneration()
    lastAuthzEpoch = authorizationEpoch.value
  }

  function markDirty({ invalidated = true } = {}) {
    needsRevalidate.value = true
    if (invalidated) {
      cacheInvalidated.value = true
    }
  }

  function isStale(now = Date.now()) {
    if (cacheInvalidated.value || needsRevalidate.value) return true
    if (lastSessionGen !== getSessionGeneration() || lastAuthzEpoch !== authorizationEpoch.value) return true
    if (!lastLoadedAt.value) return true
    return now - lastLoadedAt.value > staleMs
  }

  async function mountLoad() {
    if (isDisposed.value) return
    isActive.value = true
    mountedInCycle = true
    initialActivationConsumed = false
    if (typeof onLoad === 'function') {
      await onLoad({ initial: true })
    }
  }

  async function activate() {
    if (isDisposed.value) return
    isActive.value = true
    if (mountedInCycle && !initialActivationConsumed) {
      initialActivationConsumed = true
      return
    }
    restoreScroll()
    if (isStale()) {
      const fn = typeof onRevalidate === 'function' ? onRevalidate : onLoad
      if (typeof fn === 'function') {
        await fn({ initial: false, background: !cacheInvalidated.value })
      }
    }
  }

  function deactivate() {
    if (isDisposed.value) return
    saveScroll()
    isActive.value = false
    activationGeneration.value += 1
    invalidateAllChannels()
    if (typeof onDeactivateCleanup === 'function') {
      onDeactivateCleanup({ name })
    }
  }

  function dispose() {
    isDisposed.value = true
    isActive.value = false
    activationGeneration.value += 1
    invalidateAllChannels()
    detachListeners()
  }

  function onCacheInvalidatedEvent(event) {
    const tags = event?.detail?.tags
    if (!Array.isArray(tags) || tags.length === 0 || tags.some((t) => tagSet.has(t))) {
      markDirty({ invalidated: true })
    }
  }

  function onSecurityContextChanged() {
    invalidateAllChannels()
    markDirty({ invalidated: true })
    if (typeof onDeactivateCleanup === 'function') {
      onDeactivateCleanup({ name, securityReset: true })
    }
  }

  let listenersAttached = false
  function attachListeners() {
    if (listenersAttached || typeof window === 'undefined' || typeof window.addEventListener !== 'function') return
    listenersAttached = true
    window.addEventListener('nanshan-admin-cache-invalidated', onCacheInvalidatedEvent)
    window.addEventListener('nanshan-admin-session-cleared', onSecurityContextChanged)
    window.addEventListener('nanshan-admin-session-changed', onSecurityContextChanged)
    window.addEventListener('nanshan-admin-authz-changed', onSecurityContextChanged)
  }

  function detachListeners() {
    if (!listenersAttached || typeof window === 'undefined' || typeof window.removeEventListener !== 'function') return
    listenersAttached = false
    window.removeEventListener('nanshan-admin-cache-invalidated', onCacheInvalidatedEvent)
    window.removeEventListener('nanshan-admin-session-cleared', onSecurityContextChanged)
    window.removeEventListener('nanshan-admin-session-changed', onSecurityContextChanged)
    window.removeEventListener('nanshan-admin-authz-changed', onSecurityContextChanged)
  }

  attachListeners()

  if (typeof getCurrentInstance === 'function' && getCurrentInstance()) {
    onMounted(() => {
      void mountLoad()
    })
    onActivated(() => {
      void activate()
    })
    onDeactivated(() => {
      deactivate()
    })
    onBeforeUnmount(() => {
      dispose()
    })
  }

  return {
    isActive,
    isDisposed,
    lastLoadedAt,
    activationGeneration,
    requestGeneration,
    needsRevalidate,
    cacheInvalidated,
    activate,
    deactivate,
    dispose,
    mountLoad,
    markLoaded,
    markDirty,
    isStale,
    beginRequest,
    isCurrentRequest,
  }
}
