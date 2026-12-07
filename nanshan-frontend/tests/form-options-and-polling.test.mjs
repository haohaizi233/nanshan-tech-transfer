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

const { saveSession, clearSession } = await import('../src/api/client.js')
const { useFormOptionsLoader } = await import('../src/composables/useFormOptionsLoader.js')

test('useFormOptionsLoader supports failed -> retry recovery, concurrent dedup, and tag invalidation', async () => {
  localStorage.clear()
  saveSession('tok-opt', { id: 1, userNo: 'U1' }, 'ref-1')

  let attempts = 0
  let shouldFail = true

  const loader = useFormOptionsLoader({
    invalidateTags: ['users', 'organizations'],
    loader: async () => {
      attempts += 1
      await new Promise((r) => setTimeout(r, 15))
      if (shouldFail) throw new Error('network error')
    },
  })

  assert.equal(loader.status.value, 'idle')

  // First attempt fails -> status is failed (NOT ready), retry is possible
  const ok1 = await loader.ensureLoaded()
  assert.equal(ok1, false)
  assert.equal(loader.status.value, 'failed')
  assert.equal(loader.error.value, 'network error')
  assert.equal(attempts, 1)

  // Retry succeeds -> transitions to ready, concurrent calls share inflight
  shouldFail = false
  const [ok2, ok3] = await Promise.all([loader.retry(), loader.ensureLoaded()])
  assert.equal(ok2, true)
  assert.equal(ok3, true)
  assert.equal(loader.status.value, 'ready')
  assert.equal(attempts, 2)

  // Subsequent ensureLoaded reuses ready state without extra calls
  const ok4 = await loader.ensureLoaded()
  assert.equal(ok4, true)
  assert.equal(attempts, 2)

  // Cache invalidation event marks options stale -> next ensureLoaded reloads
  window.dispatchEvent(new CustomEvent('nanshan-admin-cache-invalidated', { detail: { tags: ['users'] } }))
  assert.equal(loader.status.value, 'stale')
  const ok5 = await loader.ensureLoaded()
  assert.equal(ok5, true)
  assert.equal(attempts, 3)

  // Session clear resets to idle
  clearSession()
  assert.equal(loader.status.value, 'idle')
  loader.dispose()
})
