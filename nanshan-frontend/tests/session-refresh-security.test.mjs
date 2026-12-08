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

const listeners = new Map()
globalThis.localStorage = createMemoryStorage()
globalThis.location = { origin: 'http://127.0.0.1:4173', pathname: '/admin/overview', assign: () => {} }
globalThis.window = globalThis
globalThis.addEventListener = (type, fn) => {
  if (!listeners.has(type)) listeners.set(type, new Set())
  listeners.get(type).add(fn)
}
globalThis.removeEventListener = (type, fn) => {
  listeners.get(type)?.delete(fn)
}
globalThis.dispatchEvent = (evt) => {
  const type = evt?.type || ''
  for (const fn of listeners.get(type) || []) fn(evt)
  return true
}

const client = await import('../src/api/client.js')
const access = await import('../src/utils/adminAccess.js')

const {
  api,
  saveSession,
  clearSession,
  clearSessionIfCurrent,
  getToken,
  getRefreshToken,
  getSessionGeneration,
  getLoginSessionIdentity,
  getCredentialRevision,
} = client

test('concurrent 401 triggers only one refresh and replays safely', async () => {
  localStorage.clear()
  saveSession('access-1', { id: 101, userNo: 'A101' }, 'refresh-1')
  let refreshCount = 0
  let dataCount = 0

  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url)
    if (u.endsWith('/auth/refresh')) {
      refreshCount += 1
      await new Promise((r) => setTimeout(r, 30))
      return new Response(
        JSON.stringify({ code: 0, message: 'ok', data: { accessToken: 'access-2', refreshToken: 'refresh-2' } }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    dataCount += 1
    const auth = opts.headers?.Authorization || ''
    if (auth === 'Bearer access-1') {
      return new Response(JSON.stringify({ code: 40100, message: 'expired' }), { status: 401 })
    }
    return new Response(JSON.stringify({ code: 0, message: 'ok', data: { ok: true, auth } }), { status: 200 })
  }

  const genBefore = getSessionGeneration()
  const [r1, r2] = await Promise.all([
    api('/admin/items', { params: { page: 1 }, skipErrorToast: true }),
    api('/admin/items', { params: { page: 2 }, skipErrorToast: true }),
  ])
  assert.equal(refreshCount, 1)
  assert.equal(dataCount, 4)
  assert.equal(r1.auth, 'Bearer access-2')
  assert.equal(r2.auth, 'Bearer access-2')
  assert.equal(getToken(), 'access-2')
  assert.equal(getRefreshToken(), 'refresh-2')
  assert.equal(getSessionGeneration(), genBefore, 'same-session token rotation must not bump sessionGeneration')
})

test('logout during refresh prevents old token resurrection', async () => {
  localStorage.clear()
  saveSession('access-a', { id: 1, userNo: 'A1' }, 'refresh-a')
  let resolveRefresh
  let replayAttempted = false

  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url)
    if (u.endsWith('/auth/refresh')) {
      return await new Promise((resolve) => {
        resolveRefresh = () =>
          resolve(
            new Response(
              JSON.stringify({ code: 0, message: 'ok', data: { accessToken: 'access-a-new', refreshToken: 'refresh-a-new' } }),
              { status: 200 }
            )
          )
      })
    }
    if (opts.headers?.Authorization === 'Bearer access-a') {
      return new Response(JSON.stringify({ code: 40100, message: 'expired' }), { status: 401 })
    }
    replayAttempted = true
    return new Response(JSON.stringify({ code: 0, data: {} }), { status: 200 })
  }

  const reqPromise = api('/admin/test', { skipErrorToast: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 15))
  clearSession()
  resolveRefresh()
  const err = await reqPromise
  assert.equal(err.status, 401)
  assert.equal(getToken(), '')
  assert.equal(getRefreshToken(), '')
  assert.equal(replayAttempted, false)
})

test('account switch during refresh discards old refresh and preserves new session', async () => {
  localStorage.clear()
  saveSession('access-a', { id: 1, userNo: 'A1' }, 'refresh-a')
  let resolveRefreshA
  let replayedWith = []

  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url)
    if (u.endsWith('/auth/refresh')) {
      return await new Promise((resolve) => {
        resolveRefreshA = () =>
          resolve(
            new Response(
              JSON.stringify({ code: 0, message: 'ok', data: { accessToken: 'access-a-resurrected', refreshToken: 'refresh-a-resurrected' } }),
              { status: 200 }
            )
          )
      })
    }
    if (opts.headers?.Authorization === 'Bearer access-a') {
      return new Response(JSON.stringify({ code: 40100, message: 'expired' }), { status: 401 })
    }
    replayedWith.push(opts.headers?.Authorization)
    return new Response(JSON.stringify({ code: 0, data: { who: 'b' } }), { status: 200 })
  }

  const reqA = api('/admin/list', { skipErrorToast: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 15))
  saveSession('access-b', { id: 2, userNo: 'B2' }, 'refresh-b')
  resolveRefreshA()

  const errA = await reqA
  assert.equal(errA.status, 401)
  assert.equal(getToken(), 'access-b')
  assert.equal(getRefreshToken(), 'refresh-b')
  assert.deepEqual(replayedWith, [])
})

test('aborted request during refresh does not replay after refresh succeeds', async () => {
  localStorage.clear()
  saveSession('access-1', { id: 10, userNo: 'U10' }, 'refresh-1')
  const ac = new AbortController()
  let resolveRefresh
  let replayCount = 0

  globalThis.fetch = async (url, opts = {}) => {
    if (String(url).endsWith('/auth/refresh')) {
      return await new Promise((resolve) => {
        resolveRefresh = () =>
          resolve(
            new Response(
              JSON.stringify({ code: 0, message: 'ok', data: { accessToken: 'access-2', refreshToken: 'refresh-2' } }),
              { status: 200 }
            )
          )
      })
    }
    if (opts.headers?.Authorization === 'Bearer access-1') {
      return new Response(JSON.stringify({ code: 40100, message: 'expired' }), { status: 401 })
    }
    replayCount += 1
    return new Response(JSON.stringify({ code: 0, data: {} }), { status: 200 })
  }

  const req = api('/admin/aborted', { signal: ac.signal, skipErrorToast: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 15))
  ac.abort()
  resolveRefresh()
  const err = await req
  assert.equal(err.name, 'AbortError')
  assert.equal(replayCount, 0)
})

test('old session 401 response cannot clear newly logged-in session', async () => {
  localStorage.clear()
  saveSession('access-old', { id: 1, userNo: 'A1' }, 'refresh-old')
  let resolveOld401

  globalThis.fetch = async (url) => {
    if (String(url).includes('/old-slow')) {
      return await new Promise((resolve) => {
        resolveOld401 = () => resolve(new Response(JSON.stringify({ code: 40100 }), { status: 401 }))
      })
    }
    return new Response(JSON.stringify({ code: 0, data: { ok: true } }), { status: 200 })
  }

  const slowReq = api('/admin/old-slow', { skipErrorToast: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 15))
  saveSession('access-new', { id: 2, userNo: 'B2' }, 'refresh-new')
  resolveOld401()

  const err = await slowReq
  assert.equal(err.code, 'STALE_SESSION')
  assert.equal(getToken(), 'access-new')
  assert.equal(access.authorizationEpoch.value >= 0, true)
})

test('P9-R2: same user logout & re-login creates new loginSessionIdentity and isolates old 403/retry/200 responses', async () => {
  localStorage.clear()
  saveSession('acc-user1-s1', { id: 10, userNo: 'U10' }, 'ref-s1')
  const loginId1 = getLoginSessionIdentity()
  const gen1 = getSessionGeneration()

  let deniedEvents = 0
  const onDenied = () => { deniedEvents += 1 }
  window.addEventListener('nanshan-admin-permissions-denied', onDenied)

  let resolveSlow403
  let rejectRetry
  let retryAttemptedWith = []
  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url)
    if (u.includes('/slow-403')) {
      return await new Promise((resolve) => {
        resolveSlow403 = () => resolve(new Response(JSON.stringify({ code: 40300, message: 'forbidden' }), { status: 403 }))
      })
    }
    if (u.includes('/retry-net')) {
      retryAttemptedWith.push(opts.headers?.Authorization)
      return await new Promise((_, reject) => {
        rejectRetry = () => reject(new Error('ECONNRESET'))
      })
    }
    return new Response(JSON.stringify({ code: 0, data: { ok: true } }), { status: 200 })
  }

  const p403 = api('/admin/slow-403', { skipErrorToast: true }).catch((e) => e)
  const pRetry = api('/admin/retry-net', { skipErrorToast: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))

  // Same user logs out and logs back in -> MUST create a brand-new loginSessionIdentity & bump sessionGeneration
  clearSession()
  saveSession('acc-user1-s2', { id: 10, userNo: 'U10' }, 'ref-s2')
  const loginId2 = getLoginSessionIdentity()
  assert.notEqual(loginId2, loginId1)
  assert.ok(getSessionGeneration() > gen1)

  resolveSlow403()
  rejectRetry()
  const err403 = await p403
  const errRetry = await pRetry
  assert.equal(err403.code, 'STALE_SESSION')
  assert.equal(errRetry.code, 'STALE_SESSION')
  assert.equal(deniedEvents, 0, 'old session 403 must not emit nanshan-admin-permissions-denied for new session')
  assert.deepEqual(retryAttemptedWith, ['Bearer acc-user1-s1'], 'old GET must not retry with new session token')

  window.removeEventListener('nanshan-admin-permissions-denied', onDenied)
})

test('P9-R2: cross-tab dual refresh — Tab A fails after Tab B already rotated token adopts Tab B token without clearing session', async () => {
  localStorage.clear()
  saveSession('acc-tab-1', { id: 88, userNo: 'U88' }, 'ref-tab-1')
  const loginId = getLoginSessionIdentity()
  const genBefore = getSessionGeneration()
  const revBefore = getCredentialRevision()

  let resolveTabARefresh
  let replayAuth = ''
  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url)
    if (u.endsWith('/auth/refresh')) {
      return await new Promise((resolve) => {
        resolveTabARefresh = () =>
          resolve(new Response(JSON.stringify({ code: 40100, message: 'refresh token already rotated' }), { status: 401 }))
      })
    }
    if (opts.headers?.Authorization === 'Bearer acc-tab-1') {
      return new Response(JSON.stringify({ code: 40100 }), { status: 401 })
    }
    replayAuth = opts.headers?.Authorization
    return new Response(JSON.stringify({ code: 0, data: { ok: true } }), { status: 200 })
  }

  const reqA = api('/admin/cross-tab', { skipErrorToast: true })
  await new Promise((r) => setTimeout(r, 15))

  // Simulate Tab B succeeding in rotating the token for the SAME login session
  localStorage.setItem('nanshan_admin_token', 'acc-tab-2-from-B')
  localStorage.setItem('nanshan_admin_refresh_token', 'ref-tab-2-from-B')
  localStorage.setItem('nanshan_admin_cred_rev', String(revBefore + 1))

  // Now Tab A's refresh fails (because single-use refresh token was consumed by Tab B)
  resolveTabARefresh()
  const res = await reqA
  assert.equal(res.ok, true)
  assert.equal(replayAuth, 'Bearer acc-tab-2-from-B')
  assert.equal(getToken(), 'acc-tab-2-from-B')
  assert.equal(getLoginSessionIdentity(), loginId)
  assert.equal(getSessionGeneration(), genBefore, 'cross-tab rotation of same login session must not bump sessionGeneration')
})

test('P9-R3 P0-B: atomic session record keeps token/refresh consistent and transient 503 refresh does not clear valid session', async () => {
  localStorage.clear()
  saveSession('acc-atomic-1', { id: 99, userNo: 'U99' }, 'ref-atomic-1')
  const rawRec = JSON.parse(localStorage.getItem('nanshan_admin_session_record'))
  assert.equal(rawRec.accessToken, 'acc-atomic-1')
  assert.equal(rawRec.refreshToken, 'ref-atomic-1')
  assert.equal(rawRec.credentialRevision, 1)
  assert.ok(rawRec.loginSessionId)

  globalThis.fetch = async (url) => {
    const u = String(url)
    if (u.endsWith('/auth/refresh')) {
      return new Response(JSON.stringify({ code: 503, message: 'upstream busy' }), { status: 503 })
    }
    return new Response(JSON.stringify({ code: 40100, message: 'expired' }), { status: 401 })
  }

  let caught = null
  try {
    await api('/admin/transient-check', { skipErrorToast: true })
  } catch (err) {
    caught = err
  }
  assert.ok(caught)
  assert.equal(caught.code, 'NETWORK_ERROR')
  // 503 临时故障不得清空有效会话
  assert.equal(getToken(), 'acc-atomic-1')
  assert.ok(localStorage.getItem('nanshan_admin_session_record'))
})

test('P9-R4 P0-D: clearSessionIfCurrent refuses to clear after credentialRevision rotates & logout tombstone blocks legacy resurrection', async () => {
  localStorage.clear()
  saveSession('acc-cond-1', { id: 101, userNo: 'U101' }, 'ref-cond-1')
  const loginId = getLoginSessionIdentity()
  const rev1 = getCredentialRevision()
  assert.equal(rev1, 1)

  // Sibling tab rotates credentialRevision in the SAME loginSessionId
  saveSession('acc-cond-2', { id: 101, userNo: 'U101' }, 'ref-cond-2', { isTokenRotation: true })
  assert.equal(getCredentialRevision(), 2)

  // Old refresh failure with rev1 must NOT clear the rotated rev2 session
  const resStale = await clearSessionIfCurrent(loginId, rev1)
  assert.equal(resStale.cleared, false)
  assert.equal(resStale.reason, 'credential_rotated')
  assert.equal(getToken(), 'acc-cond-2')

  // Current rev2 clear succeeds and writes logout tombstone
  const resCurrent = await clearSessionIfCurrent(loginId, 2)
  assert.equal(resCurrent.cleared, true)
  assert.equal(getToken(), '')
  assert.equal(localStorage.getItem('nanshan_admin_session_logged_out'), '1')

  // Stale legacy token key left behind cannot resurrect cleared session while tombstone is set
  localStorage.setItem('nanshan_admin_token', 'stale-legacy-token')
  assert.equal(getToken(), '')
})
