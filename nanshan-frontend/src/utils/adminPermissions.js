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

export function hasAdminPerm(ctx, permission) {
  if (!permission || permission === '__admin_self__') return true
  if (!ctx) return true // 未加载完成前由服务端兜底，避免闪烁误杀
  if (ctx.isSuperAdmin || (Array.isArray(ctx.permissions) && ctx.permissions.includes('*'))) {
    return true
  }
  return Array.isArray(ctx.permissions) && ctx.permissions.includes(permission)
}

export function filterMenuByPermissions(menuList, ctx) {
  if (!Array.isArray(menuList)) return []
  return menuList.filter(item => {
    const req = item.permission || MENU_PERMISSIONS[item.path]
    return hasAdminPerm(ctx, req)
  })
}

export function requiredPermissionForPath(path) {
  if (!path || !path.startsWith('/admin')) return null
  const entries = Object.entries(MENU_PERMISSIONS).sort((a, b) => b[0].length - a[0].length)
  for (const [prefix, perm] of entries) {
    if (path === prefix || path.startsWith(`${prefix}/`)) {
      return perm
    }
  }
  return null
}

export function canAccessAdminPath(path, ctx) {
  const req = requiredPermissionForPath(path)
  return hasAdminPerm(ctx, req)
}
