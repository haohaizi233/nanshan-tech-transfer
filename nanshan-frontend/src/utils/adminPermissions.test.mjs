import test from 'node:test'
import assert from 'node:assert/strict'
import {
  canAccessAdminPath,
  filterMenuByPermissions,
  hasAdminPerm,
} from './adminPermissions.js'

test('hasAdminPerm enforces super_admin wildcard and explicit permissions', () => {
  const superCtx = { isSuperAdmin: true, permissions: ['*'] }
  assert.equal(hasAdminPerm(superCtx, 'system.admin.grant'), true)

  const auditorCtx = { isSuperAdmin: false, permissions: ['audit.read', 'system.overview.read'] }
  assert.equal(hasAdminPerm(auditorCtx, 'audit.read'), true)
  assert.equal(hasAdminPerm(auditorCtx, 'ai.strategy.publish'), false)
  assert.equal(hasAdminPerm(auditorCtx, '__admin_self__'), true)
})

test('filterMenuByPermissions and canAccessAdminPath hide unauthorized modules', () => {
  const aiOpsCtx = {
    isSuperAdmin: false,
    permissions: ['ai.overview.read', 'ai.strategy.read'],
  }
  const menu = [
    { name: '数据概览', path: '/admin/overview' },
    { name: 'AI推荐管理', path: '/admin/ai' },
    { name: '系统管理', path: '/admin/system' },
    { name: '安全中心', path: '/admin/security' },
  ]
  const visible = filterMenuByPermissions(menu, aiOpsCtx)
  assert.deepEqual(visible.map(m => m.path), ['/admin/ai', '/admin/security'])
  assert.equal(canAccessAdminPath('/admin/ai/strategies', aiOpsCtx), true)
  assert.equal(canAccessAdminPath('/admin/system/administrators', aiOpsCtx), false)
})
