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
    adopted: source === 'router',
  }
  markNavStart(id, targetPath)
  return id
}

/**
 * 统一导航所有权：
 * 如果用户交互（如 AdminSidebar）刚为同一目标（或父级模块如 /admin/ai -> /admin/ai/overview）
 * 创建了尚未被 router 认领的 pending 导航编号，router.beforeEach 仅认领一次并标记 adopted=true；
 * 并发同路径或不同 query 导航永远分配新的独立 navigationId。
 */
export function adoptOrBeginNavigation(targetPath) {
  const cur = adminNavigationState.value
  const targetNorm = normalizePath(targetPath)
  const pendingNorm = normalizePath(cur.pendingRoute)
  if (
    cur.navigationStatus === 'pending' &&
    !cur.adopted &&
    cur.source !== 'router' &&
    cur.navigationId > 0 &&
    pendingNorm &&
    (pendingNorm === targetNorm || targetNorm.startsWith(`${pendingNorm}/`) || pendingNorm.startsWith(`${targetNorm}/`))
  ) {
    adminNavigationState.value = {
      ...cur,
      pendingRoute: String(targetPath || ''),
      adopted: true,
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

export function commitNavigation(committedPath, navId) {
  const cur = adminNavigationState.value
  if (navId != null) {
    if (navId !== cur.navigationId) return false
  } else if (cur.navigationStatus === 'pending') {
    // 未显式传入 navId 时不得覆盖正在进行的事务
    return false
  }
  const resolvedId = navId ?? cur.navigationId
  markNavCommit(resolvedId, committedPath)
  adminNavigationState.value = {
    pendingRoute: '',
    committedRoute: String(committedPath || ''),
    navigationId: cur.navigationId,
    navigationStatus: 'committed',
    navigationError: '',
  }
  return true
}

export function cancelNavigation(navId, reason = '') {
  const cur = adminNavigationState.value
  if (navId != null) {
    if (navId !== cur.navigationId) return false
  } else if (cur.navigationStatus === 'pending') {
    return false
  }
  const resolvedId = navId ?? cur.navigationId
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

export function failNavigation(errorMessage = '', navId) {
  const cur = adminNavigationState.value
  if (navId != null && navId !== cur.navigationId) return false
  const resolvedId = navId ?? cur.navigationId
  markNavFail(resolvedId)
  adminNavigationState.value = {
    ...cur,
    pendingRoute: '',
    navigationStatus: 'failed',
    navigationError: String(errorMessage || ''),
  }
  return true
}

if (typeof window !== 'undefined') {
  window.__NANSHAN_NAV_STATE__ = () => ({ ...adminNavigationState.value })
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
