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
  authorizationEpoch,
} = await import('../src/utils/adminAccess.js')
const { PERMISSION_STATES, canAccessAdminPath } = await import('../src/utils/adminPermissions.js')

test('ensureAdminAccess reuses hot snapshot across 10 navigations with 1 API call and isolates token switch', async () => {
  let fetchCount = 0
  let currentToken = 'token-admin-a'
  let scopePayload = {
    userId: 1,
    userNo: 'A001',
    roleCode: 'super_admin',
    dataScope: 'all',
    organizationIds: [],
    isSuperAdmin: true,
    isPlatformAdmin: true,
    authorizationVersion: 1,
    permissions: ['*'],
  }
  localStorage.setItem('nanshan_admin_token', currentToken)
  localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 1, roles: ['admin'] }))

  globalThis.fetch = async (url) => {
    if (String(url).includes('/admin/me/permissions')) {
      fetchCount += 1
      const data = currentToken === 'token-admin-a'
        ? scopePayload
        : {
            userId: 2,
            userNo: 'B002',
            roleCode: 'org_reviewer',
            dataScope: 'organization',
            organizationIds: [12],
            isSuperAdmin: false,
            isPlatformAdmin: false,
            authorizationVersion: 2,
            permissions: ['business.read'],
          }
      return new Response(
        JSON.stringify({ code: 0, message: 'ok', data }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    return new Response(JSON.stringify({ code: 0, data: {} }), { status: 200 })
  }

  invalidateAdminAccess()
  const first = await ensureAdminAccess()
  assert.equal(first.loadState, PERMISSION_STATES.READY)
  assert.equal(fetchCount, 1)
  const initialEpoch = authorizationEpoch.value

  // 10 consecutive route checks within soft TTL -> 0 additional API calls, epoch stable
  for (let i = 0; i < 10; i += 1) {
    const ctx = await ensureAdminAccess()
    assert.equal(ctx.userId, 1)
    assert.equal(canAccessAdminPath('/admin/achievements', ctx), true)
  }
  assert.equal(fetchCount, 1)
  assert.equal(authorizationEpoch.value, initialEpoch)

  // Concurrent refresh coalesces to single-flight, unchanged scope does NOT bump epoch
  const [r1, r2, r3] = await Promise.all([
    refreshAdminAccess({ force: true }),
    refreshAdminAccess({ force: true }),
    refreshAdminAccess({ force: true }),
  ])
  assert.equal(r1.userId, 1)
  assert.equal(r2.userId, 1)
  assert.equal(r3.userId, 1)
  assert.equal(fetchCount, 2)
  assert.equal(authorizationEpoch.value, initialEpoch)

  // Narrowing dataScope / organizationIds MUST bump authorizationEpoch
  scopePayload = {
    ...scopePayload,
    roleCode: 'org_admin',
    dataScope: 'organization',
    organizationIds: [9, 10],
    isSuperAdmin: false,
    permissions: ['business.read'],
  }
  await refreshAdminAccess({ force: true })
  assert.equal(authorizationEpoch.value, initialEpoch + 1)

  // Token switch immediately invalidates previous session snapshot, fetches new user's permissions, and bumps epoch
  currentToken = 'token-admin-b'
  localStorage.setItem('nanshan_admin_token', currentToken)
  localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 2, roles: ['admin'] }))
  const switched = await ensureAdminAccess()
  assert.equal(switched.userId, 2)
  assert.equal(switched.isSuperAdmin, false)
  assert.equal(switched.dataScope, 'organization')
  assert.deepEqual(switched.organizationIds, [12])
  assert.equal(canAccessAdminPath('/admin/system/roles', switched), false)
  assert.equal(fetchCount, 4)
  assert.equal(authorizationEpoch.value, initialEpoch + 2)

  // Clear session blocks access and prevents stale snapshot reuse
  localStorage.removeItem('nanshan_admin_token')
  localStorage.removeItem('nanshan_admin_user')
  clearAdminAccess()
  const cleared = await ensureAdminAccess()
  assert.equal(cleared.loadState, PERMISSION_STATES.EXPIRED)
  assert.equal(canAccessAdminPath('/admin/achievements', adminPermissionContext.value), false)
  assert.equal(getAdminAccessMeta().sessionToken, '')
})

test('P9-R2: explicit permission revocation and invalidateAdminAccess({ revoke: true }) bump authorizationEpoch', async () => {
  localStorage.clear()
  localStorage.setItem('nanshan_admin_token', 'tok-rbac-1')
  localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 5, roles: ['admin'] }))

  let mode = 'ready'
  globalThis.fetch = async () => {
    if (mode === '403') {
      return new Response(JSON.stringify({ code: 40300, message: 'revoked' }), { status: 403 })
    }
    return new Response(
      JSON.stringify({
        code: 0,
        data: {
          userId: 5,
          userNo: 'A005',
          roleCode: 'operator',
          dataScope: 'all',
          organizationIds: [],
          isSuperAdmin: false,
          isPlatformAdmin: true,
          authorizationVersion: 1,
          permissions: ['business.read'],
        },
      }),
      { status: 200 }
    )
  }

  invalidateAdminAccess()
  await ensureAdminAccess()
  const epochReady = authorizationEpoch.value

  // Explicit 403 revocation must bump authorizationEpoch and fail closed
  mode = '403'
  const revoked = await refreshAdminAccess({ force: true })
  assert.equal(revoked.loadState, PERMISSION_STATES.FAILED)
  assert.ok(authorizationEpoch.value > epochReady)

  // Restore ready, then verify invalidateAdminAccess({ revoke: true }) bumps epoch immediately
  mode = 'ready'
  await refreshAdminAccess({ force: true })
  const epochBeforeRevoke = authorizationEpoch.value
  invalidateAdminAccess({ revoke: true })
  assert.equal(authorizationEpoch.value, epochBeforeRevoke + 1)
})
