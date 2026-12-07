import test from 'node:test'
import assert from 'node:assert/strict'

function createMemoryStorage() {
  const store = new Map()
  return {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => { store.set(k, String(v)) },
    removeItem: (k) => { store.delete(k) },
    clear: () => { store.clear() },
  }
}

globalThis.localStorage = createMemoryStorage()
globalThis.location = { origin: 'http://127.0.0.1:4173' }
globalThis.window = globalThis

const {
  ensureAdminAccess,
  refreshAdminAccess,
  invalidateAdminAccess,
  clearAdminAccess,
  getAdminAccessMeta,
  adminPermissionContext,
} = await import('../src/utils/adminAccess.js')
const { PERMISSION_STATES, canAccessAdminPath } = await import('../src/utils/adminPermissions.js')

test('ensureAdminAccess reuses hot snapshot across 10 navigations with 1 API call and isolates token switch', async () => {
  let fetchCount = 0
  let currentToken = 'token-admin-a'
  localStorage.setItem('nanshan_admin_token', currentToken)
  localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 1, roles: ['admin'] }))

  globalThis.fetch = async (url) => {
    if (String(url).includes('/admin/me/permissions')) {
      fetchCount += 1
      return new Response(
        JSON.stringify({
          code: 0,
          message: 'ok',
          data: {
            userId: currentToken === 'token-admin-a' ? 1 : 2,
            isSuperAdmin: currentToken === 'token-admin-a',
            isPlatformAdmin: currentToken === 'token-admin-a',
            authorizationVersion: currentToken === 'token-admin-a' ? 1 : 2,
            permissions: currentToken === 'token-admin-a' ? ['*'] : ['business.read'],
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    return new Response(JSON.stringify({ code: 0, data: {} }), { status: 200 })
  }

  invalidateAdminAccess()
  const first = await ensureAdminAccess()
  assert.equal(first.loadState, PERMISSION_STATES.READY)
  assert.equal(fetchCount, 1)

  // 10 consecutive route checks within soft TTL -> 0 additional API calls
  for (let i = 0; i < 10; i += 1) {
    const ctx = await ensureAdminAccess()
    assert.equal(ctx.userId, 1)
    assert.equal(canAccessAdminPath('/admin/achievements', ctx), true)
  }
  assert.equal(fetchCount, 1)

  // Concurrent refresh coalesces to single-flight
  const [r1, r2, r3] = await Promise.all([
    refreshAdminAccess({ force: true }),
    refreshAdminAccess({ force: true }),
    refreshAdminAccess({ force: true }),
  ])
  assert.equal(r1.userId, 1)
  assert.equal(r2.userId, 1)
  assert.equal(r3.userId, 1)
  assert.equal(fetchCount, 2)

  // Token switch immediately invalidates previous session snapshot and fetches new user's permissions
  currentToken = 'token-admin-b'
  localStorage.setItem('nanshan_admin_token', currentToken)
  const switched = await ensureAdminAccess()
  assert.equal(switched.userId, 2)
  assert.equal(switched.isSuperAdmin, false)
  assert.equal(canAccessAdminPath('/admin/system/roles', switched), false)
  assert.equal(fetchCount, 3)

  // Clear session blocks access and prevents stale snapshot reuse
  localStorage.removeItem('nanshan_admin_token')
  clearAdminAccess()
  const cleared = await ensureAdminAccess()
  assert.equal(cleared.loadState, PERMISSION_STATES.EXPIRED)
  assert.equal(canAccessAdminPath('/admin/achievements', adminPermissionContext.value), false)
  assert.equal(getAdminAccessMeta().sessionToken, '')
})
