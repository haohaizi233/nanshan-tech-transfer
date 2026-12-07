import test from 'node:test'
import assert from 'node:assert/strict'
import { performance } from 'node:perf_hooks'
import { adaptSubgraphToG6 } from '../src/utils/knowledge-graph/graphAdapter.js'
import {
  computeInteractionStateDelta,
  createSerialRenderScheduler,
} from '../src/utils/knowledge-graph/graphRenderScheduler.js'

function buildSyntheticSubgraph(nodeCount, edgeCount) {
  const types = ['achievement', 'demand', 'institution', 'technology', 'inventor']
  const nodes = Array.from({ length: nodeCount }, (_, i) => {
    const entityType = types[i % types.length]
    const entityId = i + 1
    return {
      id: `${entityType}:${entityId}`,
      entityType,
      entityId,
      label: `实体节点-${entityType}-${entityId}`,
      hop: i === 0 ? 0 : (i % 3) + 1,
      pagerank: 1 / (i + 1),
    }
  })

  const edges = Array.from({ length: edgeCount }, (_, i) => {
    const src = nodes[i % nodeCount]
    const dst = nodes[(i * 7 + 3) % nodeCount]
    return {
      id: `edge:${i + 1}`,
      source: src.id,
      target: dst.id === src.id ? nodes[(i + 1) % nodeCount].id : dst.id,
      relationType: i % 2 === 0 ? 'matched_with' : 'in_technology',
      relationSource: i % 5 === 0 ? 'ai_suggested' : 'confirmed_fact',
      confidence: 0.85,
      reviewStatus: 'approved',
    }
  })

  return { root: nodes[0]?.id, nodes, edges }
}

const SCALES = [
  [80, 200],
  [200, 500],
  [500, 1500],
  [1000, 3000],
]

test('adaptSubgraphToG6 benchmarks across 80/200 to 1000/3000 scales', () => {
  const timings = []
  for (const [nodeCount, edgeCount] of SCALES) {
    const raw = buildSyntheticSubgraph(nodeCount, edgeCount)
    const t0 = performance.now()
    const adapted = adaptSubgraphToG6(raw, { focusNodeId: raw.root })
    const elapsedMs = Number((performance.now() - t0).toFixed(2))
    assert.equal(adapted.nodes.length, nodeCount)
    assert.equal(adapted.edges.length, edgeCount)
    assert.ok(elapsedMs < 250, `scale ${nodeCount}/${edgeCount} took ${elapsedMs}ms`)
    timings.push({ nodeCount, edgeCount, elapsedMs })
  }
  console.log('KG_PERF_BENCHMARK=' + JSON.stringify(timings))
})

test('computeInteractionStateDelta updates O(1) elements on single-node click and minimal diff on path highlight', () => {
  const allNodeIds = Array.from({ length: 1000 }, (_, i) => `n:${i + 1}`)
  const allEdgeIds = Array.from({ length: 3000 }, (_, i) => `e:${i + 1}`)

  // Click node 5 -> only n:5 is updated
  const d1 = computeInteractionStateDelta(null, { selectedNodeId: 'n:5' }, { allNodeIds, allEdgeIds })
  assert.equal(d1.changedCount, 1)
  assert.deepEqual(d1.updates, { 'n:5': ['selected'] })

  // Click node 12 -> only n:5 (cleared) and n:12 (selected) are updated
  const d2 = computeInteractionStateDelta(d1.nextState, { selectedNodeId: 'n:12' }, { allNodeIds, allEdgeIds })
  assert.equal(d2.changedCount, 2)
  assert.deepEqual(d2.updates, { 'n:5': [], 'n:12': ['selected'] })

  // Enable path highlight -> sets active on path and inactive on others
  const d3 = computeInteractionStateDelta(
    d2.nextState,
    { selectedNodeId: 'n:12', highlightNodeIds: ['n:12', 'n:13'], highlightEdgeIds: ['e:1'] },
    { allNodeIds, allEdgeIds, focusNodeId: 'n:1' },
  )
  assert.deepEqual(d3.updates['n:12'], ['selected', 'active'])
  assert.deepEqual(d3.updates['n:13'], ['active'])
  assert.equal(d3.updates['n:1'], undefined)
  assert.deepEqual(d3.updates['n:2'], ['inactive'])
  assert.deepEqual(d3.updates['e:1'], ['active'])
})

test('createSerialRenderScheduler runs renders strictly serially and coalesces intermediate tasks', async () => {
  const executed = []
  let active = 0
  let maxConcurrent = 0

  const scheduler = createSerialRenderScheduler(async (task) => {
    active += 1
    maxConcurrent = Math.max(maxConcurrent, active)
    await new Promise((r) => setTimeout(r, 20))
    executed.push(task.id)
    active -= 1
  })

  await Promise.all([
    scheduler.schedule({ id: 1 }),
    scheduler.schedule({ id: 2 }),
    scheduler.schedule({ id: 3 }),
    scheduler.schedule({ id: 4 }),
  ])

  assert.equal(maxConcurrent, 1)
  // Task 1 starts immediately, tasks 2 & 3 are coalesced into latest task 4
  assert.deepEqual(executed, [1, 4])

  scheduler.dispose()
  await scheduler.schedule({ id: 5 })
  assert.deepEqual(executed, [1, 4])
})
