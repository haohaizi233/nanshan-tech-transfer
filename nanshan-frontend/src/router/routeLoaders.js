// 统一路由 Chunk 预加载注册表：保持 Vite 可静态分析的动态 import()
import { adminNavigationState } from '../utils/adminNavigation.js'

export const ROUTE_LOADERS = {
  '/admin/overview': () => import('../views/admin/OverviewView.vue'),
  '/admin/achievements': () => import('../views/admin/AchievementView.vue'),
  '/admin/achievement-imports': () => import('../views/admin/AchievementImportView.vue'),
  '/admin/requirements': () => import('../views/admin/RequirementView.vue'),
  '/admin/cooperation': () => import('../views/admin/CooperationView.vue'),
  '/admin/transfer-workbench': () => import('../views/admin/TransferWorkbenchView.vue'),
  '/admin/capital': () => import('../views/admin/CapitalView.vue'),
  '/admin/institutions': () => import('../views/admin/InstitutionView.vue'),
  '/admin/membership-review': () => import('../views/admin/MembershipReviewView.vue'),
  '/admin/users': () => import('../views/admin/UserView.vue'),
  '/admin/ai': () => import('../views/admin/AiConfigView.vue'),
  '/admin/content': () => import('../views/admin/ContentView.vue'),
  '/admin/system': () => import('../views/admin/SystemView.vue'),
  '/admin/logs': () => import('../views/admin/LogView.vue'),
  '/admin/knowledge-graph': () => import('../views/admin/KnowledgeGraphView.vue'),
}

const HIGH_FREQ_PRELOAD_ORDER = [
  '/admin/achievements',
  '/admin/requirements',
  '/admin/cooperation',
  '/admin/institutions',
  '/admin/users',
]

// 知识图谱（含 AntV G6）与安全敏感页不参与自动空闲预加载
const PRELOAD_EXCLUDED = new Set(['/admin/knowledge-graph', '/admin/security'])

const loadedPaths = new Set()
const inflightPreloads = new Map()
const queue = []
let activeCount = 0
let idleHandle = null
let sessionRevision = 0

function shouldSkipPreload() {
  if (typeof navigator === 'undefined') return false
  const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection
  if (!conn) return false
  if (conn.saveData) return true
  return conn.effectiveType === '2g' || conn.effectiveType === 'slow-2g'
}

function maxPreloadConcurrency() {
  if (typeof navigator === 'undefined') return 2
  const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection
  if (conn?.effectiveType === '3g') return 1
  if (Number(navigator.hardwareConcurrency || 8) <= 4) return 1
  return 2
}

function drainQueue() {
  if (adminNavigationState.value.navigationStatus === 'pending') {
    setTimeout(drainQueue, 120)
    return
  }
  const limit = maxPreloadConcurrency()
  while (activeCount < limit && queue.length > 0) {
    const { path, rev } = queue.shift()
    if (rev !== sessionRevision || loadedPaths.has(path) || inflightPreloads.has(path)) continue
    const loader = ROUTE_LOADERS[path]
    if (!loader) continue
    activeCount += 1
    const p = Promise.resolve()
      .then(() => loader())
      .then(() => {
        if (rev === sessionRevision) loadedPaths.add(path)
      })
      .catch(() => {
        // 预加载失败不影响正常路由导航
      })
      .finally(() => {
        inflightPreloads.delete(path)
        activeCount = Math.max(0, activeCount - 1)
        drainQueue()
      })
    inflightPreloads.set(path, p)
  }
}

export function preloadRouteChunk(rawPath, { allowHeavy = false } = {}) {
  const path = String(rawPath || '').replace(/\/+$/, '')
  if (!path || shouldSkipPreload()) return
  if (!allowHeavy && PRELOAD_EXCLUDED.has(path)) return
  if (!ROUTE_LOADERS[path] || loadedPaths.has(path) || inflightPreloads.has(path)) return
  if (queue.some((item) => item.path === path && item.rev === sessionRevision)) return
  queue.push({ path, rev: sessionRevision })
  drainQueue()
}

export function scheduleIdlePreloads(authorizedPaths = []) {
  if (shouldSkipPreload() || typeof window === 'undefined') return
  const allowed = new Set(authorizedPaths.map((p) => String(p).replace(/\/+$/, '')))
  const targets = HIGH_FREQ_PRELOAD_ORDER.filter((p) => allowed.has(p) && !loadedPaths.has(p))
  if (!targets.length) return

  const rev = sessionRevision
  const run = () => {
    idleHandle = null
    if (rev !== sessionRevision) return
    targets.forEach((p) => preloadRouteChunk(p))
  }
  if (typeof window.requestIdleCallback === 'function') {
    idleHandle = window.requestIdleCallback(run, { timeout: 2500 })
  } else {
    idleHandle = window.setTimeout(run, 800)
  }
}

export function clearRoutePreloads() {
  sessionRevision += 1
  queue.length = 0
  if (idleHandle != null && typeof window !== 'undefined') {
    if (typeof window.cancelIdleCallback === 'function') {
      window.cancelIdleCallback(idleHandle)
    } else {
      clearTimeout(idleHandle)
    }
    idleHandle = null
  }
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('nanshan-admin-session-cleared', clearRoutePreloads)
}
