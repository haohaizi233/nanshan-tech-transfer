export const PERMISSION_STATES = {
  LOADING: 'loading',
  READY: 'ready',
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
  '/admin/ai': 'ai.overview.read',
  '/admin/content': 'content.read',
  '/admin/system': 'system.overview.read',
  '/admin/logs': 'audit.read',
  '/admin/security': '__admin_self__',
}

export const SUBROUTE_PERMISSIONS = {
  '/admin/ai/overview': 'ai.overview.read',
  '/admin/ai/records': 'ai.recommendation.read',
  '/admin/ai/strategy': 'ai.strategy.read',
  '/admin/ai/strategies': 'ai.strategy.read',
  '/admin/ai/taxonomy': 'ai.strategy.read',
  '/admin/ai/lab': 'ai.lab.execute',
  '/admin/ai/feedback': 'ai.feedback.read',
  '/admin/ai/runtime': 'ai.model.monitor',
  '/admin/system/overview': 'system.overview.read',
  '/admin/system/administrators': 'system.admin.read',
  '/admin/system/roles': 'system.role.read',
  '/admin/system/config': 'system.config.read',
  '/admin/system/integrations': 'system.integration.read',
  '/admin/system/maintenance': 'system.config.read',
  ...MENU_PERMISSIONS,
}

export function hasAdminPerm(ctx, permission) {
  if (!permission || permission === '__deny__') return false
  if (permission === '__admin_self__') return true
  if (!ctx) return false
  if (ctx.loadState && ctx.loadState !== PERMISSION_STATES.READY) return false
  if (ctx.isSuperAdmin || (Array.isArray(ctx.permissions) && ctx.permissions.includes('*'))) {
    return true
  }
  return Array.isArray(ctx.permissions) && ctx.permissions.includes(permission)
}

export function filterMenuByPermissions(menuList, ctx) {
  if (!Array.isArray(menuList)) return []
  return menuList.filter((item) => {
    const req = item.permission || MENU_PERMISSIONS[item.path] || '__deny__'
    return hasAdminPerm(ctx, req)
  })
}

export function requiredPermissionForPath(path) {
  if (!path || !path.startsWith('/admin')) return null
  const clean = path.split('?')[0].replace(/\/+$/, '') || '/admin'
  const entries = Object.entries(SUBROUTE_PERMISSIONS).sort((a, b) => b[0].length - a[0].length)
  for (const [prefix, perm] of entries) {
    if (clean === prefix || clean.startsWith(`${prefix}/`)) {
      return perm
    }
  }
  return '__deny__'
}

export function canAccessAdminPath(path, ctx) {
  const req = requiredPermissionForPath(path)
  if (!req) return true
  return hasAdminPerm(ctx, req)
}
