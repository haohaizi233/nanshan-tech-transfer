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
  fetchCachedQuery,
  invalidateQueryTags,
  clearQueryCache,
  getQueryCacheStats,
} = await import('../src/api/adminQueryCache.js')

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
