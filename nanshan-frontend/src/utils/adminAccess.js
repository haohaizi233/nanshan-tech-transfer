import { ref, shallowRef } from 'vue'
import {
  api,
  getSavedUser,
  getSessionGeneration,
  getSessionIdentity,
  getToken,
} from '../api/client.js'
import { hasAdminPerm, PERMISSION_STATES } from './adminPermissions.js'

const SOFT_TTL_MS = 20_000
const HARD_TTL_MS = 120_000

const EMPTY_CONTEXT = { loadState: PERMISSION_STATES.UNINITIALIZED, permissions: [] }

export const adminPermissionContext = shallowRef(EMPTY_CONTEXT)
export const isRefreshingPermissions = ref(false)
export const authorizationEpoch = ref(0)

export function canAdmin(permission) {
  return hasAdminPerm(adminPermissionContext.value, permission)
}

let revision = 0
let flight = null
let lastScopeSignature = ''
let meta = {
  sessionToken: '',
  sessionGeneration: 0,
  sessionIdentity: '',
  authorizationVersion: null,
  fetchedAt: 0,
  softExpiresAt: 0,
  hardExpiresAt: 0,
  lastStatus: PERMISSION_STATES.UNINITIALIZED,
}

function sortedStrings(list) {
  if (!Array.isArray(list)) return []
  return list.map((item) => String(item)).sort()
}

export function computeAuthzScopeSignature(ctx) {
  if (!ctx) return ''
  if (ctx.loadState === PERMISSION_STATES.EXPIRED) return '__expired__'
  if (ctx.loadState !== PERMISSION_STATES.READY && ctx.loadState !== PERMISSION_STATES.STALE && !ctx.legacyOrganization) {
    return ''
  }
  return JSON.stringify({
    userId: ctx.userId ?? null,
    userNo: String(ctx.userNo || ''),
    roleCode: String(ctx.roleCode || ''),
    dataScope: String(ctx.dataScope || ''),
    organizationIds: sortedStrings(ctx.organizationIds),
    permissions: sortedStrings(ctx.permissions),
    isSuperAdmin: Boolean(ctx.isSuperAdmin),
    isPlatformAdmin: Boolean(ctx.isPlatformAdmin),
    legacyOrganization: Boolean(ctx.legacyOrganization),
    authorizationVersion: ctx.authorizationVersion ?? null,
    scopes: ctx.scopes || [],
  })
}

function dispatchAuthzChanged(reason) {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    const detail = { authorizationEpoch: authorizationEpoch.value, reason }
    const evt = typeof CustomEvent === 'function'
      ? new CustomEvent('nanshan-admin-authz-changed', { detail })
      : new Event('nanshan-admin-authz-changed')
    window.dispatchEvent(evt)
  }
}

function applyPermissionContext(nextContext, reason = 'update') {
  const prevReady = Boolean(lastScopeSignature)
  const nextSig = computeAuthzScopeSignature(nextContext)
  if (
    nextContext?.loadState === PERMISSION_STATES.EXPIRED ||
    (nextContext?.loadState === PERMISSION_STATES.FAILED && !nextContext?.legacyOrganization)
  ) {
    if (prevReady) {
      authorizationEpoch.value += 1
      lastScopeSignature = ''
      dispatchAuthzChanged(reason)
    }
  } else if (nextSig && nextSig !== lastScopeSignature) {
    if (prevReady) {
      authorizationEpoch.value += 1
      dispatchAuthzChanged(reason)
    }
    lastScopeSignature = nextSig
  }
  if (!isSnapshotEqual(adminPermissionContext.value, nextContext)) {
    adminPermissionContext.value = nextContext
  }
}

function isSnapshotEqual(a, b) {
  if (a === b) return true
  if (!a || !b) return false
  if (a.loadState !== b.loadState) return false
  if (Boolean(a.isSuperAdmin) !== Boolean(b.isSuperAdmin)) return false
  if (Boolean(a.isPlatformAdmin) !== Boolean(b.isPlatformAdmin)) return false
  if (Boolean(a.legacyOrganization) !== Boolean(b.legacyOrganization)) return false
  if (a.authorizationVersion !== b.authorizationVersion) return false
  if (a.userId !== b.userId) return false
  if (String(a.userNo || '') !== String(b.userNo || '')) return false
  if (String(a.roleCode || '') !== String(b.roleCode || '')) return false
  if (String(a.dataScope || '') !== String(b.dataScope || '')) return false
  const orgA = sortedStrings(a.organizationIds)
  const orgB = sortedStrings(b.organizationIds)
  if (orgA.length !== orgB.length) return false
  for (let i = 0; i < orgA.length; i += 1) {
    if (orgA[i] !== orgB[i]) return false
  }
  const pA = sortedStrings(a.permissions)
  const pB = sortedStrings(b.permissions)
  if (pA.length !== pB.length) return false
  for (let i = 0; i < pA.length; i += 1) {
    if (pA[i] !== pB[i]) return false
  }
  const sA = JSON.stringify(a.scopes || [])
  const sB = JSON.stringify(b.scopes || [])
  return sA === sB
}

function hasValidSnapshotForToken(token, now = Date.now()) {
  if (!token) return false
  const currentGen = getSessionGeneration()
  const currentIdentity = getSessionIdentity()
  if (meta.sessionGeneration !== currentGen || meta.sessionIdentity !== currentIdentity) return false
  const ctx = adminPermissionContext.value
  if (!ctx) return false
  if (ctx.loadState !== PERMISSION_STATES.READY && ctx.loadState !== PERMISSION_STATES.STALE) {
    return false
  }
  if (!meta.hardExpiresAt || now >= meta.hardExpiresAt) return false
  const storedAuthz = typeof localStorage !== 'undefined' ? localStorage.getItem('nanshan_admin_authz_version') : null
  if (storedAuthz != null && meta.authorizationVersion != null && String(meta.authorizationVersion) !== storedAuthz) {
    return false
  }
  return true
}

export function getAdminAccessMeta() {
  return {
    ...meta,
    revision,
    authorizationEpoch: authorizationEpoch.value,
    isRefreshing: isRefreshingPermissions.value,
  }
}

export function clearAdminAccess() {
  revision += 1
  flight = undefined
  isRefreshingPermissions.value = false
  meta = {
    sessionToken: '',
    sessionGeneration: 0,
    sessionIdentity: '',
    authorizationVersion: null,
    fetchedAt: 0,
    softExpiresAt: 0,
    hardExpiresAt: 0,
    lastStatus: PERMISSION_STATES.EXPIRED,
  }
  applyPermissionContext({ loadState: PERMISSION_STATES.EXPIRED, permissions: [] }, 'cleared')
}

export function invalidateAdminAccess({ revoke = false } = {}) {
  revision += 1
  flight = undefined
  isRefreshingPermissions.value = false
  meta = {
    sessionToken: '',
    sessionGeneration: 0,
    sessionIdentity: '',
    authorizationVersion: null,
    fetchedAt: 0,
    softExpiresAt: 0,
    hardExpiresAt: 0,
    lastStatus: PERMISSION_STATES.LOADING,
  }
  if (revoke && lastScopeSignature) {
    authorizationEpoch.value += 1
    lastScopeSignature = ''
    dispatchAuthzChanged('revoked')
  }
  adminPermissionContext.value = { loadState: PERMISSION_STATES.LOADING, permissions: [] }
}

export async function refreshAdminAccess({ force = false, background = false } = {}) {
  const token = getToken()
  if (!token) {
    clearAdminAccess()
    return adminPermissionContext.value
  }

  const startSessionGen = getSessionGeneration()
  const startIdentity = getSessionIdentity()
  const now = Date.now()
  if (!force && hasValidSnapshotForToken(token, now)) {
    if (now < meta.softExpiresAt) {
      return adminPermissionContext.value
    }
    if (background && flight?.sessionGeneration === startSessionGen && flight?.sessionIdentity === startIdentity) {
      return flight.promise
    }
  }

  if (flight?.sessionGeneration === startSessionGen && flight?.sessionIdentity === startIdentity) {
    return flight.promise
  }

  const requestRevision = revision
  const isBackgroundRefresh = background && hasValidSnapshotForToken(token, now)
  if (!isBackgroundRefresh && adminPermissionContext.value?.loadState === PERMISSION_STATES.UNINITIALIZED) {
    adminPermissionContext.value = { loadState: PERMISSION_STATES.LOADING, permissions: [] }
  }
  isRefreshingPermissions.value = true

  const promise = (async () => {
    let context
    try {
      const data = await api('/admin/me/permissions', { skipErrorToast: true, signal: AbortSignal.timeout(8000) })
      context = { ...data, loadState: PERMISSION_STATES.READY }
    } catch (error) {
      const roles = getSavedUser()?.roles || []
      const legacyOrganization = error.status === 403 && roles.includes('org_admin') && !roles.includes('admin')
      const expired = !getToken() || error.status === 401
      // 后台软刷新遇到瞬时网络错误时，若当前快照仍在硬有效期内且非 401/403 明确吊销，可保留 STALE 快照；
      // 401/403 或无有效快照时绝不保留旧权限。
      if (isBackgroundRefresh && !expired && error.status !== 403 && hasValidSnapshotForToken(token, Date.now())) {
        const staleCtx = { ...adminPermissionContext.value, loadState: PERMISSION_STATES.STALE }
        if (!isSnapshotEqual(adminPermissionContext.value, staleCtx)) {
          adminPermissionContext.value = staleCtx
        }
        meta.lastStatus = PERMISSION_STATES.STALE
        return adminPermissionContext.value
      }
      context = {
        loadState: expired ? PERMISSION_STATES.EXPIRED : PERMISSION_STATES.FAILED,
        permissions: [],
        legacyOrganization,
      }
    }

    if (requestRevision !== revision) return adminPermissionContext.value
    const currentToken = getToken()
    if (!currentToken) {
      clearAdminAccess()
      return adminPermissionContext.value
    }
    if (getSessionGeneration() !== startSessionGen || getSessionIdentity() !== startIdentity) {
      return refreshAdminAccess({ force: true })
    }

    const doneAt = Date.now()
    if (context.loadState === PERMISSION_STATES.READY) {
      meta = {
        sessionToken: currentToken,
        sessionGeneration: startSessionGen,
        sessionIdentity: startIdentity,
        authorizationVersion: context.authorizationVersion ?? null,
        fetchedAt: doneAt,
        softExpiresAt: doneAt + SOFT_TTL_MS,
        hardExpiresAt: doneAt + HARD_TTL_MS,
        lastStatus: PERMISSION_STATES.READY,
      }
      if (context.authorizationVersion != null && typeof localStorage !== 'undefined') {
        localStorage.setItem('nanshan_admin_authz_version', String(context.authorizationVersion))
      }
    } else {
      meta = {
        sessionToken: '',
        sessionGeneration: 0,
        sessionIdentity: '',
        authorizationVersion: null,
        fetchedAt: doneAt,
        softExpiresAt: 0,
        hardExpiresAt: 0,
        lastStatus: context.loadState,
      }
    }

    applyPermissionContext(context, 'refresh')
    return adminPermissionContext.value
  })()

  flight = { token, sessionGeneration: startSessionGen, sessionIdentity: startIdentity, promise }
  try {
    return await promise
  } finally {
    if (flight?.promise === promise) {
      flight = undefined
      isRefreshingPermissions.value = false
    }
  }
}

export async function ensureAdminAccess() {
  const token = getToken()
  if (!token) {
    clearAdminAccess()
    return adminPermissionContext.value
  }
  const now = Date.now()
  if (hasValidSnapshotForToken(token, now)) {
    if (now >= meta.softExpiresAt) {
      if (adminPermissionContext.value.loadState === PERMISSION_STATES.READY) {
        adminPermissionContext.value = { ...adminPermissionContext.value, loadState: PERMISSION_STATES.STALE }
      }
      void refreshAdminAccess({ background: true })
    }
    return adminPermissionContext.value
  }
  // 若之前存在有效授权快照但已超过硬过期时间（hardExpiresAt），立即隔离旧作用域数据
  if (lastScopeSignature && meta.hardExpiresAt && now >= meta.hardExpiresAt) {
    authorizationEpoch.value += 1
    lastScopeSignature = ''
    dispatchAuthzChanged('hard_expired')
  }
  return refreshAdminAccess({ force: true })
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('nanshan-admin-session-cleared', () => {
    clearAdminAccess()
  })
  window.addEventListener('nanshan-admin-session-changed', () => {
    invalidateAdminAccess()
  })
  window.addEventListener('nanshan-admin-token-rotated', () => {
    if (meta.sessionToken) {
      meta.sessionToken = getToken()
    }
  })
}
