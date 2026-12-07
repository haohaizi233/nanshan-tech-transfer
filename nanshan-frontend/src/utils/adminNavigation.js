import { shallowRef } from 'vue'
import { markNavCommit, markNavStart } from './adminPerfMonitor.js'

export const adminNavigationState = shallowRef({
  pendingRoute: '',
  committedRoute: '',
  navigationId: 0,
  navigationStatus: 'idle', // 'idle' | 'pending' | 'committed' | 'failed'
  navigationError: '',
})

let nextNavId = 0

export function beginNavigation(targetPath) {
  nextNavId += 1
  const id = nextNavId
  adminNavigationState.value = {
    ...adminNavigationState.value,
    pendingRoute: String(targetPath || ''),
    navigationId: id,
    navigationStatus: 'pending',
    navigationError: '',
  }
  markNavStart(id, targetPath)
  return id
}

export function commitNavigation(committedPath, navId = adminNavigationState.value.navigationId) {
  if (navId && navId < adminNavigationState.value.navigationId) return
  markNavCommit(navId || adminNavigationState.value.navigationId, committedPath)
  adminNavigationState.value = {
    pendingRoute: '',
    committedRoute: String(committedPath || ''),
    navigationId: adminNavigationState.value.navigationId,
    navigationStatus: 'committed',
    navigationError: '',
  }
}

export function failNavigation(errorMessage = '', navId = adminNavigationState.value.navigationId) {
  if (navId && navId < adminNavigationState.value.navigationId) return
  adminNavigationState.value = {
    ...adminNavigationState.value,
    pendingRoute: '',
    navigationStatus: 'failed',
    navigationError: String(errorMessage || ''),
  }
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
