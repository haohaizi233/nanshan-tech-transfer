import { shallowRef } from 'vue'
import { cancelNavMark, markNavCommit, markNavFail, markNavStart } from './adminPerfMonitor.js'

export const adminNavigationState = shallowRef({
  pendingRoute: '',
  committedRoute: '',
  navigationId: 0,
  navigationStatus: 'idle', // 'idle' | 'pending' | 'committed' | 'failed'
  navigationError: '',
})

let nextNavId = 0

function normalizePath(p) {
  return String(p || '').split(/[?#]/)[0].replace(/\/+$/, '') || '/'
}

export function beginNavigation(targetPath, { source = 'router' } = {}) {
  nextNavId += 1
  const id = nextNavId
  adminNavigationState.value = {
    ...adminNavigationState.value,
    pendingRoute: String(targetPath || ''),
    navigationId: id,
    navigationStatus: 'pending',
    navigationError: '',
    source,
  }
  markNavStart(id, targetPath)
  return id
}

/**
 * 统一导航所有权：
 * 如果用户交互（如 AdminSidebar）刚为同一目标（或父级模块如 /admin/ai -> /admin/ai/overview）
 * 创建了 pending 导航编号，router.beforeEach 直接复用该编号，不再产生第二个导航编号。
 */
export function adoptOrBeginNavigation(targetPath) {
  const cur = adminNavigationState.value
  const targetNorm = normalizePath(targetPath)
  const pendingNorm = normalizePath(cur.pendingRoute)
  if (
    cur.navigationStatus === 'pending' &&
    cur.navigationId > 0 &&
    pendingNorm &&
    (pendingNorm === targetNorm || targetNorm.startsWith(`${pendingNorm}/`) || pendingNorm.startsWith(`${targetNorm}/`))
  ) {
    if (pendingNorm !== targetNorm) {
      adminNavigationState.value = {
        ...cur,
        pendingRoute: String(targetPath || ''),
      }
    }
    return cur.navigationId
  }
  return beginNavigation(targetPath, { source: 'router' })
}

export function updateNavigationTarget(navId, nextPath) {
  if (!navId || navId < adminNavigationState.value.navigationId) return
  if (adminNavigationState.value.navigationStatus !== 'pending') return
  adminNavigationState.value = {
    ...adminNavigationState.value,
    pendingRoute: String(nextPath || ''),
  }
}

export function commitNavigation(committedPath, navId = adminNavigationState.value.navigationId) {
  if (navId && navId < adminNavigationState.value.navigationId) return false
  const resolvedId = navId || adminNavigationState.value.navigationId
  markNavCommit(resolvedId, committedPath)
  adminNavigationState.value = {
    pendingRoute: '',
    committedRoute: String(committedPath || ''),
    navigationId: adminNavigationState.value.navigationId,
    navigationStatus: 'committed',
    navigationError: '',
  }
  return true
}

export function cancelNavigation(navId = adminNavigationState.value.navigationId, reason = '') {
  if (navId && navId < adminNavigationState.value.navigationId) return false
  const cur = adminNavigationState.value
  const resolvedId = navId || cur.navigationId
  cancelNavMark(resolvedId)
  if (cur.navigationStatus !== 'pending') return false
  adminNavigationState.value = {
    pendingRoute: '',
    committedRoute: cur.committedRoute,
    navigationId: cur.navigationId,
    navigationStatus: cur.committedRoute ? 'committed' : 'idle',
    navigationError: String(reason || ''),
  }
  return true
}

export function failNavigation(errorMessage = '', navId = adminNavigationState.value.navigationId) {
  if (navId && navId < adminNavigationState.value.navigationId) return false
  const resolvedId = navId || adminNavigationState.value.navigationId
  markNavFail(resolvedId)
  adminNavigationState.value = {
    ...adminNavigationState.value,
    pendingRoute: '',
    navigationStatus: 'failed',
    navigationError: String(errorMessage || ''),
  }
  return true
}

export function resetNavigation(committedPath = '') {
  nextNavId += 1
  adminNavigationState.value = {
    pendingRoute: '',
    committedRoute: String(committedPath || ''),
    navigationId: nextNavId,
    navigationStatus: 'idle',
    navigationError: '',
  }
}
