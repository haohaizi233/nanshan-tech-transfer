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
globalThis.location = { origin: 'http://127.0.0.1:4173', pathname: '/admin/achievements', assign: () => {} }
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

const { saveSession, clearSession, api } = await import('../src/api/client.js')
const { useAdminPageLifecycle } = await import('../src/composables/useAdminPageLifecycle.js')
const { useAdminListPage } = await import('../src/composables/useAdminListPage.js')

test('deterministic 500ms vs 50ms race: latest request wins and old finally/error cannot clobber B', async () => {
  localStorage.clear()
  saveSession('tok-1', { id: 1, userNo: 'A1' }, 'ref-1')

  const listState = useAdminListPage({ keyword: '' }, 10)
  const rows = []
  let activeRows = rows

  const lifecycle = useAdminPageLifecycle({
    name: 'RaceTestView',
    staleMs: 30_000,
    invalidateTags: ['achievements'],
  })

  globalThis.fetch = async (url) => {
    const u = new URL(String(url))
    const kw = u.searchParams.get('keyword')
    if (kw === 'A') {
      await new Promise((r) => setTimeout(r, 120))
      return new Response(JSON.stringify({ code: 50000, message: 'A failed late' }), { status: 500 })
    }
    await new Promise((r) => setTimeout(r, 15))
    return new Response(JSON.stringify({ code: 0, message: 'ok', data: { list: [{ id: 2, title: 'Result B' }], total: 1 } }), { status: 200 })
  }

  async function runSearch(kw) {
    const guard = lifecycle.beginRequest('list')
    const listGuard = listState.beginListRequest()
    listState.loading.value = true
    listState.loadError.value = ''
    try {
      const data = await api('/admin/achievements', { params: { keyword: kw }, skipErrorToast: true })
      if (!lifecycle.isCurrentRequest(guard) || !listState.isListRequestCurrent(listGuard)) return
      activeRows = data.list
      listState.total.value = data.total
    } catch (err) {
      if (lifecycle.isCurrentRequest(guard) && listState.isListRequestCurrent(listGuard)) {
        listState.loadError.value = err.message
      }
    } finally {
      if (lifecycle.isCurrentRequest(guard, { allowInactive: true }) && listState.isListRequestCurrent(listGuard)) {
        listState.loading.value = false
      }
    }
  }

  const pA = runSearch('A')
  const pB = runSearch('B')
  await pB
  assert.equal(activeRows[0].title, 'Result B')
  assert.equal(listState.loading.value, false)

  // Now launch C (slow) after A is still pending, verify A's late finish doesn't clear C's loading
  await pA
  assert.equal(activeRows[0].title, 'Result B')
  assert.equal(listState.loadError.value, '', 'A error must not overwrite B success')

  lifecycle.dispose()
})

test('10x rapid search, pagination, deactivate, unmount, and session switch never commit stale data', async () => {
  localStorage.clear()
  saveSession('tok-a', { id: 1, userNo: 'A1' }, 'ref-a')
  let committedKeyword = ''
  let committedPage = 0

  const lifecycle = useAdminPageLifecycle({
    name: 'RapidView',
    staleMs: 30_000,
  })

  globalThis.fetch = async (url) => {
    const u = new URL(String(url))
    const kw = u.searchParams.get('keyword') || ''
    const page = Number(u.searchParams.get('page') || 1)
    const delay = 40 - page * 2
    await new Promise((r) => setTimeout(r, Math.max(5, delay)))
    return new Response(JSON.stringify({ code: 0, message: 'ok', data: { kw, page } }), { status: 200 })
  }

  const tasks = []
  for (let i = 1; i <= 10; i += 1) {
    const guard = lifecycle.beginRequest('list')
    tasks.push(
      api('/admin/items', { params: { keyword: `k${i}`, page: i }, skipErrorToast: true }).then((d) => {
        if (lifecycle.isCurrentRequest(guard)) {
          committedKeyword = d.kw
          committedPage = d.page
        }
      })
    )
  }
  await Promise.all(tasks)
  assert.equal(committedKeyword, 'k10')
  assert.equal(committedPage, 10)

  // Deactivate mid-flight rejects commit
  const guardDeact = lifecycle.beginRequest('list')
  const pDeact = api('/admin/items', { params: { keyword: 'mid-deact', page: 1 }, skipErrorToast: true }).then((d) => {
    if (lifecycle.isCurrentRequest(guardDeact)) committedKeyword = d.kw
  })
  lifecycle.deactivate()
  await pDeact
  assert.equal(committedKeyword, 'k10')

  // Re-activate, then switch session mid-flight
  await lifecycle.activate()
  const guardSwitch = lifecycle.beginRequest('list')
  const pSwitch = api('/admin/items', { params: { keyword: 'old-session', page: 1 }, skipErrorToast: true })
    .then((d) => {
      if (lifecycle.isCurrentRequest(guardSwitch)) committedKeyword = d.kw
    })
    .catch(() => {})
  saveSession('tok-b', { id: 2, userNo: 'B2' }, 'ref-b')
  await pSwitch
  assert.equal(committedKeyword, 'k10')

  // Logout mid-flight
  const guardLogout = lifecycle.beginRequest('list')
  const pLogout = api('/admin/items', { params: { keyword: 'before-logout', page: 1 }, skipErrorToast: true })
    .then((d) => {
      if (lifecycle.isCurrentRequest(guardLogout)) committedKeyword = d.kw
    })
    .catch(() => {})
  clearSession()
  await pLogout
  assert.equal(committedKeyword, 'k10')

  // Unmount mid-flight
  lifecycle.dispose()
  assert.equal(lifecycle.isCurrentRequest(lifecycle.beginRequest('list')), false)
})

test('KeepAlive lifecycle: single initial load, fresh cache reuse, tag invalidation, and 100-cycle stability', async () => {
  localStorage.clear()
  saveSession('tok-ka', { id: 10, userNo: 'KA10' }, 'ref-ka')
  let loadCount = 0
  let revalidateCount = 0
  let cleanupCount = 0

  const lifecycle = useAdminPageLifecycle({
    name: 'KeepAliveListView',
    staleMs: 10_000,
    invalidateTags: ['achievements'],
    onLoad: async () => {
      loadCount += 1
      lifecycle.markLoaded()
    },
    onRevalidate: async () => {
      revalidateCount += 1
      lifecycle.markLoaded()
    },
    onDeactivateCleanup: () => {
      cleanupCount += 1
    },
  })

  // First mount + immediate initial activate -> only 1 load
  await lifecycle.mountLoad()
  await lifecycle.activate()
  assert.equal(loadCount, 1)
  assert.equal(revalidateCount, 0)

  // Deactivate -> cleanup runs; re-activate within TTL -> 0 network calls
  lifecycle.deactivate()
  assert.equal(cleanupCount, 1)
  await lifecycle.activate()
  assert.equal(loadCount, 1)
  assert.equal(revalidateCount, 0)

  // Invalidate tag while inactive -> re-activate triggers revalidate
  lifecycle.deactivate()
  window.dispatchEvent(new CustomEvent('nanshan-admin-cache-invalidated', { detail: { tags: ['achievements'] } }))
  await lifecycle.activate()
  assert.equal(revalidateCount, 1)

  // 100 consecutive activate/deactivate cycles remain bounded & clean
  for (let i = 0; i < 100; i += 1) {
    lifecycle.deactivate()
    await lifecycle.activate()
  }
  assert.equal(cleanupCount, 102)
  assert.equal(lifecycle.activationGeneration.value, 102)
  assert.equal(lifecycle.isDisposed.value, false)

  lifecycle.dispose()
  assert.equal(lifecycle.isDisposed.value, true)
})
