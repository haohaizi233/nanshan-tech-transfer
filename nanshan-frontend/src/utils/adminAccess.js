import { shallowRef } from 'vue'
import { api, getSavedUser, getToken } from '../api/client.js'
import { hasAdminPerm, PERMISSION_STATES } from './adminPermissions.js'

export const adminPermissionContext = shallowRef({ loadState: PERMISSION_STATES.LOADING, permissions: [] })

export function canAdmin(permission) {
  return hasAdminPerm(adminPermissionContext.value, permission)
}

let revision = 0
let flight

export function invalidateAdminAccess() {
  revision += 1
  flight = undefined
  adminPermissionContext.value = { loadState: PERMISSION_STATES.LOADING, permissions: [] }
}

export async function refreshAdminAccess() {
  const token = getToken()
  if (!token) {
    adminPermissionContext.value = { loadState: PERMISSION_STATES.EXPIRED, permissions: [] }
    return adminPermissionContext.value
  }
  if (flight?.token === token) return flight.promise
  const requestRevision = revision
  const promise = (async () => {
    let context
    try {
      const data = await api('/admin/me/permissions', { skipErrorToast: true, signal: AbortSignal.timeout(8000) })
      context = { ...data, loadState: PERMISSION_STATES.READY }
    } catch (error) {
      const roles = getSavedUser()?.roles || []
      const legacyOrganization = error.status === 403 && roles.includes('org_admin') && !roles.includes('admin')
      context = {
        loadState: !getToken() || error.status === 401 ? PERMISSION_STATES.EXPIRED : PERMISSION_STATES.FAILED,
        permissions: [],
        legacyOrganization,
      }
    }
    if (requestRevision !== revision) return adminPermissionContext.value
    if (token !== getToken() && getToken()) return refreshAdminAccess()
    adminPermissionContext.value = context
    if (context.authorizationVersion != null) {
      localStorage.setItem('nanshan_admin_authz_version', String(context.authorizationVersion))
    }
    return context
  })()
  flight = { token, promise }
  try {
    return await promise
  } finally {
    if (flight?.promise === promise) flight = undefined
  }
}
