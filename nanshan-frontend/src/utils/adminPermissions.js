export const PERMISSION_STATES = {
  UNINITIALIZED: 'uninitialized',
  LOADING: 'loading',
  READY: 'ready',
  STALE: 'stale',
  FAILED: 'failed',
  EXPIRED: 'expired',
}

export const MENU_PERMISSIONS = {
  '/admin/overview': 'business.read',
  '/admin/achievements': 'business.read',
  '/admin/achievement-imports': 'business.read',
  '/admin/requirements': 'business.read',
  '/admin/cooperation': 'business.read',
  '/admin/capital': 'business.read',
  '/admin/institutions': 'business.read',
  '/admin/membership-review': 'business.review',
  '/admin/users': 'business.read',
  '/admin/content': 'content.read',
  '/admin/logs': 'audit.read',
  '/admin/security': '__admin_self__',
  '/admin/knowledge-graph': 'business.read',
  '/admin/transfer-workbench': 'business.read',
}

export const SUBROUTE_PERMISSIONS = {
  '/admin/ai/overview': 'ai.overview.read',
  '/admin/ai/records': 'ai.recommendation.read',
  '/admin/ai/strategy': 'ai.strategy.read',
  '/admin/ai/lab': 'ai.lab.execute',
  '/admin/ai/feedback': 'ai.feedback.read',
  '/admin/ai/models': 'ai.model.read',
  '/admin/ai/service-policy': 'ai.model.read',
  '/admin/ai/runtime': 'ai.model.monitor',
  '/admin/ai/manage': 'ai.model.read',
  '/admin/ai/manage/models': 'ai.model.read',
  '/admin/ai/manage/providers': 'ai.credential.manage',
  '/admin/ai/manage/policies': 'ai.routing.manage',
  '/admin/ai/manage/releases': 'ai.model.read',
  '/admin/system/overview': 'system.overview.read',
  '/admin/system/administrators': 'system.admin.read',
  '/admin/system/roles': 'system.role.read',
  '/admin/system/config': 'system.config.read',
  '/admin/system/integrations': 'system.integration.read',
  '/admin/system/maintenance': 'system.config.read',
  ...MENU_PERMISSIONS,
}

const groups = ['/admin/ai', '/admin/system']
const dynamicRoutes = [
  [/^\/admin\/requirements\/[^/]+$/, 'business.read'],
  [/^\/admin\/cooperation\/[^/]+$/, 'business.read'],
]

const platformPages = new Set([
  '/admin/overview', '/admin/achievement-imports', '/admin/capital', '/admin/institutions',
  '/admin/membership-review', '/admin/content', '/admin/logs', '/admin/knowledge-graph',
])
const legacyOrgPages = new Set([
  '/admin/achievements', '/admin/requirements', '/admin/cooperation', '/admin/users', '/admin/security',
  '/admin/transfer-workbench',
])

export function firstAccessibleChild(path, ctx) {
  if (!groups.includes(path)) return null
  return Object.keys(SUBROUTE_PERMISSIONS)
    .find(child => child.startsWith(`${path}/`) && canAccessAdminPath(child, ctx)) || null
}

export function firstAccessibleAdminPath(ctx) {
  return [...Object.keys(MENU_PERMISSIONS), ...Object.keys(SUBROUTE_PERMISSIONS)]
    .find(path => path !== '/admin/security' && canAccessAdminPath(path, ctx)) || '/admin/security'
}

export function hasAdminPerm(ctx, permission) {
  if (!permission || permission === '__deny__') return false
  if (permission === '__admin_self__') return true
  if (!ctx) return false
  if (ctx.loadState && ctx.loadState !== PERMISSION_STATES.READY && ctx.loadState !== PERMISSION_STATES.STALE) {
    return false
  }
  if (ctx.isSuperAdmin || (Array.isArray(ctx.permissions) && ctx.permissions.includes('*'))) {
    return true
  }
  return Array.isArray(ctx.permissions) && ctx.permissions.includes(permission)
}

export function filterMenuByPermissions(menuList, ctx) {
  if (!Array.isArray(menuList)) return []
  return menuList.filter((item) => {
    if (groups.includes(item.path)) return Boolean(firstAccessibleChild(item.path, ctx))
    return (!item.permission || hasAdminPerm(ctx, item.permission)) && canAccessAdminPath(item.path, ctx)
  })
}

export function requiredPermissionForPath(path) {
  const clean = (path || '').split(/[?#]/)[0].replace(/\/+$/, '')
  if (clean !== '/admin' && !clean.startsWith('/admin/')) return null
  return SUBROUTE_PERMISSIONS[clean] || dynamicRoutes.find(([pattern]) => pattern.test(clean))?.[1] || '__deny__'
}

export function canAccessAdminPath(path, ctx) {
  const clean = (path || '').split(/[?#]/)[0].replace(/\/+$/, '')
  if (groups.includes(clean)) return Boolean(firstAccessibleChild(clean, ctx))
  const req = requiredPermissionForPath(clean)
  if (!req) return true
  if (ctx?.legacyOrganization) return legacyOrgPages.has(clean) || dynamicRoutes.some(([pattern]) => pattern.test(clean))
  if (ctx?.dataScope && ctx.dataScope !== 'all' &&
      (platformPages.has(clean) || groups.some(group => clean.startsWith(`${group}/`)))) return false
  return hasAdminPerm(ctx, req)
}
