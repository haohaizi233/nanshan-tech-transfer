import test from 'node:test'
import assert from 'node:assert/strict'
import { performance } from 'node:perf_hooks'
import { adaptSubgraphToG6 } from '../src/utils/knowledge-graph/graphAdapter.js'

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
