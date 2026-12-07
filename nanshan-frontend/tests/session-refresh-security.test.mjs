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
  getToken,
  getRefreshToken,
  getSessionGeneration,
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
