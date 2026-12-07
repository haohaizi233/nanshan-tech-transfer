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
globalThis.location = { origin: 'http://127.0.0.1:4173' }
globalThis.window = globalThis
globalThis.addEventListener = (type, fn) => {
  if (!listeners.has(type)) listeners.set(type, new Set())
  listeners.get(type).add(fn)
}
globalThis.removeEventListener = (type, fn) => {
  listeners.get(type)?.delete(fn)
}
globalThis.dispatchEvent = (evt) => {
  for (const fn of listeners.get(evt?.type || '') || []) fn(evt)
  return true
}

const {
  fetchCachedQuery,
  createQueryObserver,
  buildQueryCacheKey,
  invalidateQueryTags,
  clearQueryCache,
  getQueryCacheStats,
} = await import('../src/api/adminQueryCache.js')
const { saveSession } = await import('../src/api/client.js')

test('adminQueryCache isolates sessions, coalesces single-flight, and invalidates by tag', async () => {
  clearQueryCache()
  let hits = 0
  let token = 'token-1'
  localStorage.setItem('nanshan_admin_token', token)

  globalThis.fetch = async (url) => {
    hits += 1
    return new Response(
      JSON.stringify({ code: 0, message: 'ok', data: { token, url: String(url), hits } }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    )
  }

  // Concurrent requests share single-flight
  const [a, b] = await Promise.all([
    fetchCachedQuery('/admin/achievement-categories', { params: { a: 1, b: 2 }, ttlMs: 60_000, tags: ['categories'] }),
    fetchCachedQuery('/admin/achievement-categories', { params: { b: 2, a: 1 }, ttlMs: 60_000, tags: ['categories'] }),
  ])
  assert.equal(hits, 1)
  assert.equal(a.hits, 1)
  assert.equal(b.hits, 1)

  // Hot cache hit -> 0 network calls
  const c = await fetchCachedQuery('/admin/achievement-categories', { params: { a: 1, b: 2 }, ttlMs: 60_000, tags: ['categories'] })
  assert.equal(hits, 1)
  assert.equal(c.hits, 1)

  // Session switch -> never reuses previous user's cached payload
  token = 'token-2'
  localStorage.setItem('nanshan_admin_token', token)
  const d = await fetchCachedQuery('/admin/achievement-categories', { params: { a: 1, b: 2 }, ttlMs: 60_000, tags: ['categories'] })
  assert.equal(hits, 2)
  assert.equal(d.token, 'token-2')

  // Tag invalidation forces refetch
  invalidateQueryTags(['categories'])
  const e = await fetchCachedQuery('/admin/achievement-categories', { params: { a: 1, b: 2 }, ttlMs: 60_000, tags: ['categories'] })
  assert.equal(hits, 3)
  assert.equal(e.hits, 3)

  clearQueryCache()
  assert.equal(getQueryCacheStats().size, 0)
})

test('reactive SWR observer updates subscribers on background revalidation and respects hardTtlMs', async () => {
  clearQueryCache()
  saveSession('secret-raw-token-xyz', { id: 10, userNo: 'U10' }, 'ref-10')
  let version = 1

  globalThis.fetch = async () => {
    await new Promise((r) => setTimeout(r, 15))
    return new Response(
      JSON.stringify({ code: 0, message: 'ok', data: { version } }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    )
  }

  // Key must never contain raw token
  const key = buildQueryCacheKey('/admin/dashboard/summary', { days: 7 })
  assert.equal(key.includes('secret-raw-token-xyz'), false)

  const observer = createQueryObserver('/admin/dashboard/summary', {
    ttlMs: 25,
    hardTtlMs: 200,
    staleWhileRevalidate: true,
    tags: ['dashboard'],
  })

  await observer.refetch()
  assert.equal(observer.data.value.version, 1)

  // Wait past soft TTL (25ms) but before hard TTL (200ms) -> returns stale v1 immediately, then pushes v2 reactively
  await new Promise((r) => setTimeout(r, 40))
  version = 2
  const immediate = await observer.refetch()
  assert.equal(immediate.version, 1)
  await new Promise((r) => setTimeout(r, 40))
  assert.equal(observer.data.value.version, 2)

  // Wait past hard TTL (200ms) -> must NOT return stale v2; fetches v3 synchronously
  await new Promise((r) => setTimeout(r, 220))
  version = 3
  const fresh = await observer.refetch()
  assert.equal(fresh.version, 3)
  assert.equal(observer.data.value.version, 3)

  observer.unsubscribe()
  clearQueryCache()
})

test('invalidation during inflight fetch prevents stale response from repopulating cache', async () => {
  clearQueryCache()
  saveSession('tok-inv', { id: 11, userNo: 'U11' }, 'ref-11')
  let resolveFirst
  let callCount = 0

  globalThis.fetch = async () => {
    callCount += 1
    if (callCount === 1) {
      return await new Promise((resolve) => {
        resolveFirst = () =>
          resolve(new Response(JSON.stringify({ code: 0, data: { stale: true } }), { status: 200 }))
      })
    }
    return new Response(JSON.stringify({ code: 0, data: { stale: false } }), { status: 200 })
  }

  const p1 = fetchCachedQuery('/admin/achievements', { ttlMs: 60_000, tags: ['achievements'] })
  await new Promise((r) => setTimeout(r, 10))
  invalidateQueryTags(['achievements'])
  resolveFirst()
  await p1

  // Cache must remain empty after post-invalidation resolve
  assert.equal(getQueryCacheStats().size, 0)
  const p2 = await fetchCachedQuery('/admin/achievements', { ttlMs: 60_000, tags: ['achievements'] })
  assert.equal(p2.stale, false)
  assert.equal(callCount, 2)
  clearQueryCache()
})
