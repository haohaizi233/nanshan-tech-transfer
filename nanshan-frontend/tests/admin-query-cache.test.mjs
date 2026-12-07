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
  isStaleQueryError,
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

  const p1 = fetchCachedQuery('/admin/achievements', { ttlMs: 60_000, tags: ['achievements'] }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))
  invalidateQueryTags(['achievements'])
  resolveFirst()
  const err1 = await p1
  assert.equal(isStaleQueryError(err1), true)

  // Cache must remain empty after post-invalidation resolve
  assert.equal(getQueryCacheStats().size, 0)
  const p2 = await fetchCachedQuery('/admin/achievements', { ttlMs: 60_000, tags: ['achievements'] })
  assert.equal(p2.stale, false)
  assert.equal(callCount, 2)
  clearQueryCache()
})

test('P9-R2: request A -> invalidate -> request B -> A finishes last cannot overwrite B or delete B flight or reuse A promise', async () => {
  clearQueryCache()
  saveSession('tok-race', { id: 20, userNo: 'U20' }, 'ref-20')

  let resolveA
  let resolveB
  let callCount = 0

  globalThis.fetch = async () => {
    callCount += 1
    if (callCount === 1) {
      return await new Promise((resolve) => {
        resolveA = () => resolve(new Response(JSON.stringify({ code: 0, data: { ver: 'A' } }), { status: 200 }))
      })
    }
    return await new Promise((resolve) => {
      resolveB = () => resolve(new Response(JSON.stringify({ code: 0, data: { ver: 'B' } }), { status: 200 }))
    })
  }

  const observer = createQueryObserver('/admin/demands', { ttlMs: 30_000, tags: ['demands'] })
  const pA = observer.refetch().catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))

  // Invalidate while A is in-flight
  invalidateQueryTags(['demands'])

  // Start B: must NOT reuse A's promise (callCount becomes 2)
  const pB = observer.refetch()
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(callCount, 2, 'B must not reuse invalidated A flight')

  // B finishes first, A finishes last
  resolveB()
  const resB = await pB
  assert.equal(resB.ver, 'B')
  assert.equal(observer.data.value.ver, 'B')

  resolveA()
  await pA
  assert.equal(observer.data.value.ver, 'B', 'late A must not overwrite B in observer')
  assert.equal(observer.error.value, null, 'stale A must not set observer error')

  // Verify A finally did not delete B's flight when B is still in flight
  callCount = 0
  let resolveA2
  let resolveB2
  globalThis.fetch = async () => {
    callCount += 1
    if (callCount === 1) {
      return await new Promise((resolve) => {
        resolveA2 = () => resolve(new Response(JSON.stringify({ code: 0, data: { ver: 'A2' } }), { status: 200 }))
      })
    }
    return await new Promise((resolve) => {
      resolveB2 = () => resolve(new Response(JSON.stringify({ code: 0, data: { ver: 'B2' } }), { status: 200 }))
    })
  }

  const pA2 = fetchCachedQuery('/admin/demands', { ttlMs: 30_000, tags: ['demands'], force: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 5))
  invalidateQueryTags(['demands'])
  const pB2 = fetchCachedQuery('/admin/demands', { ttlMs: 30_000, tags: ['demands'] })
  await new Promise((r) => setTimeout(r, 5))
  assert.equal(getQueryCacheStats().inflight, 1)
  resolveA2()
  await pA2
  // B2's flight must STILL be in inflightQueries until B2 resolves!
  assert.equal(getQueryCacheStats().inflight, 1)
  resolveB2()
  const resB2 = await pB2
  assert.equal(resB2.ver, 'B2')
  assert.equal(getQueryCacheStats().inflight, 0)

  observer.unsubscribe()
  clearQueryCache()
})

test('P9-R2: clearQueryCache, session/authz reset, shared consumer abort, MAX_INFLIGHT fallback, and disposed observer', async () => {
  clearQueryCache()
  saveSession('tok-shared', { id: 21, userNo: 'U21' }, 'ref-21')

  // 1. Shared flight with 2 consumers: consumer 1 aborts, consumer 2 still gets data
  let resolveShared
  globalThis.fetch = async () =>
    await new Promise((resolve) => {
      resolveShared = () => resolve(new Response(JSON.stringify({ code: 0, data: { shared: true } }), { status: 200 }))
    })

  const ac1 = new AbortController()
  const ac2 = new AbortController()
  const c1 = fetchCachedQuery('/admin/institutions', { signal: ac1.signal, tags: ['institutions'] }).catch((e) => e)
  const c2 = fetchCachedQuery('/admin/institutions', { signal: ac2.signal, tags: ['institutions'] })
  await new Promise((r) => setTimeout(r, 5))
  ac1.abort()
  const err1 = await c1
  assert.equal(err1.name, 'AbortError')
  resolveShared()
  const ok2 = await c2
  assert.equal(ok2.shared, true)

  // 2. Active observer resets on session clear and ignores late response
  const obs = createQueryObserver('/admin/institutions', { ttlMs: 30_000, tags: ['institutions'] })
  await obs.refetch()
  assert.equal(obs.data.value.shared, true)

  let resolveLate
  globalThis.fetch = async () =>
    await new Promise((resolve) => {
      resolveLate = () => resolve(new Response(JSON.stringify({ code: 0, data: { leaked: true } }), { status: 200 }))
    })
  const lateP = obs.refetch({ force: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 5))
  window.dispatchEvent(new CustomEvent('nanshan-admin-session-cleared'))
  assert.equal(obs.data.value, null, 'active observer data must reset immediately on session clear')
  resolveLate()
  await lateP
  assert.equal(obs.data.value, null, 'late response after session clear must not write back to observer')

  // 3. Disposed observer ignores late response
  saveSession('tok-shared-2', { id: 22, userNo: 'U22' }, 'ref-22')
  const obs2 = createQueryObserver('/admin/users', { ttlMs: 30_000, tags: ['users'] })
  let resolveObs2
  globalThis.fetch = async () =>
    await new Promise((resolve) => {
      resolveObs2 = () => resolve(new Response(JSON.stringify({ code: 0, data: { afterDispose: true } }), { status: 200 }))
    })
  const pObs2 = obs2.refetch().catch((e) => e)
  await new Promise((r) => setTimeout(r, 5))
  obs2.unsubscribe()
  resolveObs2()
  await pObs2
  assert.equal(obs2.data.value, null)

  // 4. MAX_INFLIGHT fallback path still rejects stale response after invalidation
  clearQueryCache()
  const resolvers = []
  globalThis.fetch = async () =>
    await new Promise((resolve) => {
      resolvers.push((val) => resolve(new Response(JSON.stringify({ code: 0, data: { val } }), { status: 200 })))
    })
  const fillers = []
  for (let i = 0; i < 25; i += 1) {
    fillers.push(fetchCachedQuery(`/admin/fill-${i}`, { tags: ['fill'] }).catch((e) => e))
  }
  await new Promise((r) => setTimeout(r, 10))
  // 25th request used MAX_INFLIGHT fallback; now invalidate all
  invalidateQueryTags(['fill', '/admin/fill-24'])
  resolvers.forEach((r, idx) => r(idx))
  const results = await Promise.all(fillers)
  assert.equal(isStaleQueryError(results[24]), true, 'MAX_INFLIGHT fallback must also reject stale response')
  clearQueryCache()
})

test('P9-R3 P0-A: MAX_INFLIGHT fallback does not coalesce stale A with B across client.js, and aborted flights are not reused', async () => {
  clearQueryCache()
  saveSession('tok-p0a', { id: 31, userNo: 'U31' }, 'ref-31')

  // Helper: fill 24 in-flight queries
  const setup24Pending = () => {
    const fillerResolvers = []
    globalThis.fetch = async () =>
      await new Promise((resolve) => {
        fillerResolvers.push(() => resolve(new Response(JSON.stringify({ code: 0, data: { filler: true } }), { status: 200 })))
      })
    const fillerPromises = []
    for (let i = 0; i < 24; i += 1) {
      fillerPromises.push(fetchCachedQuery(`/admin/r3-fill-${i}`, { tags: ['r3-fill'] }).catch((e) => e))
    }
    return { fillerPromises, fillerResolvers }
  }

  // Case 1: 24 pending + 25th fallback A -> invalidate -> B triggers NEW fetch; out-of-order (B resolves first, A resolves second)
  const { fillerPromises, fillerResolvers } = setup24Pending()
  await new Promise((r) => setTimeout(r, 10))

  let targetFetchCount = 0
  const targetResolvers = []
  globalThis.fetch = async () => {
    targetFetchCount += 1
    const seq = targetFetchCount
    return await new Promise((resolve, reject) => {
      targetResolvers.push({ seq, resolve, reject })
    })
  }

  const reqA = fetchCachedQuery('/admin/r3-target', { tags: ['r3-target'], ttlMs: 30_000 }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(targetFetchCount, 1, 'fallback request A should execute fetch #1')

  invalidateQueryTags(['r3-target'])
  const reqB = fetchCachedQuery('/admin/r3-target', { tags: ['r3-target'], ttlMs: 30_000 })
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(targetFetchCount, 2, 'request B after invalidation must NOT reuse fallback A via client.js inflightGets')

  // B resolves first with fresh v2, A resolves second with stale v1
  targetResolvers[1].resolve(new Response(JSON.stringify({ code: 0, data: { version: 2 } }), { status: 200 }))
  targetResolvers[0].resolve(new Response(JSON.stringify({ code: 0, data: { version: 1 } }), { status: 200 }))
  const [resA, resB] = await Promise.all([reqA, reqB])
  assert.equal(isStaleQueryError(resA), true, 'late fallback A must reject with StaleQueryError')
  assert.equal(resB.version, 2, 'request B must receive fresh v2')

  // Case 2: fallback A fails after invalidation, B succeeds -> observer only sees B
  invalidateQueryTags(['r3-target'])
  const reqA2 = fetchCachedQuery('/admin/r3-target', { tags: ['r3-target'], ttlMs: 30_000 }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))
  invalidateQueryTags(['r3-target'])
  const reqB2 = fetchCachedQuery('/admin/r3-target', { tags: ['r3-target'], ttlMs: 30_000 })
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(targetFetchCount, 4)
  targetResolvers[2].resolve(new Response(JSON.stringify({ code: 500, message: 'err' }), { status: 500 }))
  targetResolvers[3].resolve(new Response(JSON.stringify({ code: 0, data: { version: 3 } }), { status: 200 }))
  const [resA2, resB2] = await Promise.all([reqA2, reqB2])
  assert.equal(isStaleQueryError(resA2), true, 'stale fallback error must be converted to StaleQueryError')
  assert.equal(resB2.version, 3)

  // Case 3: session switch & permission change during fallback request
  const reqA3 = fetchCachedQuery('/admin/r3-target', { tags: ['r3-target'], force: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))
  saveSession('tok-p0a-2', { id: 32, userNo: 'U32' }, 'ref-32')
  targetResolvers[4].resolve(new Response(JSON.stringify({ code: 0, data: { leaked: true } }), { status: 200 }))
  assert.equal(isStaleQueryError(await reqA3), true, 'fallback response across session switch must be rejected')

  const reqA4 = fetchCachedQuery('/admin/r3-target', { tags: ['r3-target'], force: true }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))
  window.dispatchEvent(new CustomEvent('nanshan-admin-authz-changed', { detail: { epoch: 99 } }))
  targetResolvers[5].resolve(new Response(JSON.stringify({ code: 0, data: { leakedPerm: true } }), { status: 200 }))
  assert.equal(isStaleQueryError(await reqA4), true, 'fallback response across authz epoch change must be rejected')

  fillerResolvers.forEach((r) => r())
  await Promise.all(fillerPromises)
  clearQueryCache()

  // Case 4: All consumers of shared flight abort -> new subscriber must trigger fresh network call
  let sharedHits = 0
  const sharedResolvers = []
  globalThis.fetch = async (_url, opts) => {
    sharedHits += 1
    const seq = sharedHits
    return await new Promise((resolve, reject) => {
      if (opts?.signal) {
        opts.signal.addEventListener('abort', () => reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })), { once: true })
      }
      sharedResolvers.push({ seq, resolve })
    })
  }
  const ac1 = new AbortController()
  const ac2 = new AbortController()
  const sub1 = fetchCachedQuery('/admin/r3-shared', { signal: ac1.signal, tags: ['r3-shared'] }).catch((e) => e)
  const sub2 = fetchCachedQuery('/admin/r3-shared', { signal: ac2.signal, tags: ['r3-shared'] }).catch((e) => e)
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(sharedHits, 1)
  ac1.abort()
  ac2.abort()
  const [e1, e2] = await Promise.all([sub1, sub2])
  assert.equal(e1.name, 'AbortError')
  assert.equal(e2.name, 'AbortError')

  const sub3 = fetchCachedQuery('/admin/r3-shared', { tags: ['r3-shared'] })
  await new Promise((r) => setTimeout(r, 10))
  assert.equal(sharedHits, 2, 'new subscriber after all consumers aborted must start a fresh network request')
  sharedResolvers[1].resolve(new Response(JSON.stringify({ code: 0, data: { fresh: true } }), { status: 200 }))
  const res3 = await sub3
  assert.equal(res3.fresh, true)
  clearQueryCache()
})
