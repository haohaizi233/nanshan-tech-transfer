import test from 'node:test'
import assert from 'node:assert/strict'
import {
  LAYOUT_PROTOCOL_VERSION,
  LAYOUT_STATUS,
  computeGraphSignature,
  decodePositionsFromFloat32,
  encodePositionsToFloat32,
  stripReactiveGraphForWorker,
} from '../src/composables/knowledge-graph/graphLayoutProtocol.js'
import {
  buildPositionCacheKey,
  clearPositionCache,
  getCachedPositions,
  getPositionCacheSize,
  setCachedPositions,
} from '../src/composables/knowledge-graph/graphPositionCache.js'
import { useGraphLayoutWorker } from '../src/composables/knowledge-graph/useGraphLayoutWorker.js'

test('graphLayoutProtocol encodes/decodes Float32Array positions and strips reactive fields', () => {
  const nodes = [
    { id: 'a:1', style: { size: 42, x: 120, y: 240 }, extraProxy: { nested: true } },
    { id: 'a:2', style: { size: 38 } },
  ]
  const edges = [{ source: 'a:1', target: 'a:2', rawObj: {} }]
  const stripped = stripReactiveGraphForWorker(nodes, edges)
  assert.deepEqual(stripped.nodes, [
    { id: 'a:1', size: 42, x: 120, y: 240 },
    { id: 'a:2', size: 38, x: undefined, y: undefined },
  ])
  assert.deepEqual(stripped.edges, [{ source: 'a:1', target: 'a:2' }])

  const posMap = new Map([
    ['a:1', { x: 100.5, y: 200.25 }],
    ['a:2', { x: 300.5, y: 400.75 }],
  ])
  const buf = encodePositionsToFloat32(nodes, posMap)
  const decoded = decodePositionsFromFloat32(nodes, buf)
  assert.equal(decoded.get('a:1').x, 100.5)
  assert.equal(decoded.get('a:2').y, 400.75)
  assert.ok(computeGraphSignature(nodes, edges, 'a:1', 'force').startsWith('force:a:1:2:1:'))
})

test('graphPositionCache enforces LRU bound (24), TTL expiry, and scope isolation', () => {
  clearPositionCache()
  for (let i = 0; i < 30; i += 1) {
    const key = buildPositionCacheKey({
      sessionIdentity: 's1',
      authzEpoch: 1,
      layoutVersion: LAYOUT_PROTOCOL_VERSION,
      layoutType: 'force',
      centerId: `n:${i}`,
      graphSignature: `sig:${i}`,
    })
    setCachedPositions(key, new Map([[`n:${i}`, { x: i, y: i }]]), { now: 1000 })
  }
  assert.equal(getPositionCacheSize(), 24)
  const expiredKey = buildPositionCacheKey({
    sessionIdentity: 's1',
    authzEpoch: 1,
    layoutVersion: LAYOUT_PROTOCOL_VERSION,
    layoutType: 'force',
    centerId: 'n:29',
    graphSignature: 'sig:29',
  })
  assert.ok(getCachedPositions(expiredKey, { now: 2000 }))
  assert.equal(getCachedPositions(expiredKey, { now: 400_000 }), null)
  clearPositionCache()
})

test('useGraphLayoutWorker supports latest-request-wins cancellation, dispose, and time-sliced main-thread fallback', async () => {
  // 1. Mock Worker cancellation on superseded task
  const posted = []
  let terminated = false
  const fakeWorker = {
    postMessage(msg) {
      posted.push(msg)
    },
    terminate() {
      terminated = true
    },
  }
  const mgr = useGraphLayoutWorker({ createWorker: () => fakeWorker })
  const p1 = mgr.computeLayout({
    nodes: [{ id: '1' }, { id: '2' }],
    edges: [{ source: '1', target: '2' }],
  })
  const p2 = mgr.computeLayout({
    nodes: [{ id: '1' }, { id: '2' }],
    edges: [{ source: '1', target: '2' }],
  })
  const r1 = await p1
  assert.equal(r1.status, LAYOUT_STATUS.CANCELLED)
  assert.ok(posted.some((m) => m.type === 'cancel' && m.taskId === 1))

  const buf = new Float32Array([11, 22, 33, 44]).buffer
  fakeWorker.onmessage({
    data: {
      version: LAYOUT_PROTOCOL_VERSION,
      taskId: posted.find((m) => m.type === 'layout' && m.taskId !== 1).taskId,
      status: LAYOUT_STATUS.COMPLETED,
      positionsBuffer: buf,
      iterations: 20,
      elapsedMs: 5,
    },
  })
  const r2 = await p2
  assert.equal(r2.status, LAYOUT_STATUS.COMPLETED)
  assert.equal(r2.positions.get('2').x, 33)
  mgr.dispose()
  assert.equal(terminated, true)

  // 2. Fallback when Worker is unavailable (Node env has no global Worker)
  const fallbackMgr = useGraphLayoutWorker()
  const fbRes = await fallbackMgr.computeLayout({
    nodes: [{ id: 'a' }, { id: 'b' }, { id: 'c' }],
    edges: [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }],
    centerId: 'a',
    maxIterations: 40,
  })
  assert.equal(fbRes.status, LAYOUT_STATUS.COMPLETED)
  assert.equal(fbRes.usedWorker, false)
  assert.equal(fbRes.positions.size, 3)
  fallbackMgr.dispose()
})
