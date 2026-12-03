import test from 'node:test'
import assert from 'node:assert/strict'
import {
  PERMISSION_STATES,
  canAccessAdminPath,
  filterMenuByPermissions,
  hasAdminPerm,
} from './adminPermissions.js'

test('hasAdminPerm enforces super_admin wildcard, explicit permissions, and fail-closed loading/failed states', () => {
  const superCtx = { loadState: PERMISSION_STATES.READY, isSuperAdmin: true, permissions: ['*'] }
  assert.equal(hasAdminPerm(superCtx, 'system.admin.grant'), true)

  const auditorCtx = { loadState: PERMISSION_STATES.READY, isSuperAdmin: false, permissions: ['audit.read', 'system.overview.read'] }
  assert.equal(hasAdminPerm(auditorCtx, 'audit.read'), true)
  assert.equal(hasAdminPerm(auditorCtx, 'ai.strategy.publish'), false)
  assert.equal(hasAdminPerm(auditorCtx, '__admin_self__'), true)

  // Fail-closed when ctx is missing or still loading / failed
  assert.equal(hasAdminPerm(null, 'business.read'), false)
  assert.equal(hasAdminPerm({ loadState: PERMISSION_STATES.LOADING, permissions: ['*'] }, 'business.read'), false)
  assert.equal(hasAdminPerm({ loadState: PERMISSION_STATES.FAILED, permissions: ['*'] }, 'business.read'), false)
})

test('filterMenuByPermissions and canAccessAdminPath enforce exact sub-route permissions and default-deny unknown routes', () => {
  const overviewOnlyCtx = {
    loadState: PERMISSION_STATES.READY,
    isSuperAdmin: false,
    permissions: ['ai.overview.read', 'system.overview.read'],
  }
  const menu = [
    { name: '数据概览', path: '/admin/overview' },
    { name: 'AI推荐管理', path: '/admin/ai' },
    { name: '系统管理', path: '/admin/system' },
    { name: '安全中心', path: '/admin/security' },
  ]
  const visible = filterMenuByPermissions(menu, overviewOnlyCtx)
  assert.deepEqual(visible.map((m) => m.path), ['/admin/ai', '/admin/system', '/admin/security'])

  // Allowed overview sub-routes
  assert.equal(canAccessAdminPath('/admin/ai/overview', overviewOnlyCtx), true)
  assert.equal(canAccessAdminPath('/admin/system/overview', overviewOnlyCtx), true)

  // Denied privileged sub-routes
  assert.equal(canAccessAdminPath('/admin/ai/strategy', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/ai/lab', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/system/administrators', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/system/roles', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/system/config', overviewOnlyCtx), false)

  // Unknown admin route denied by default
  assert.equal(canAccessAdminPath('/admin/unknown-secret', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/system/unknown', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/ai/unknown', overviewOnlyCtx), false)
  assert.equal(canAccessAdminPath('/admin/ai/overview/unknown', overviewOnlyCtx), false)
})

test('submenu access does not depend on overview permission and details match one route segment', () => {
  const childOnly = { loadState: PERMISSION_STATES.READY, permissions: ['ai.strategy.read', 'business.read'] }
  const visible = filterMenuByPermissions([{ path: '/admin/ai' }, { path: '/admin/system' }], childOnly)
  assert.deepEqual(visible.map(({ path }) => path), ['/admin/ai'])
  assert.equal(canAccessAdminPath('/admin/ai/strategy', childOnly), true)
  assert.equal(canAccessAdminPath('/admin/requirements/42', childOnly), true)
  assert.equal(canAccessAdminPath('/admin/cooperation/42?tab=events', childOnly), true)
  assert.equal(canAccessAdminPath('/admin/requirements/42/unknown', childOnly), false)
})
