import assert from 'node:assert/strict'
import test from 'node:test'
import { adaptSubgraphToG6, computeNodeSize, mergeSubgraphs } from '../src/utils/knowledge-graph/graphAdapter.js'

test('adaptSubgraphToG6 prevents entity ID collisions across types and applies multi-edge curve offsets', () => {
  const subgraph = {
    root: 'achievement:1',
    nodes: [
      { id: 'achievement:1', entityType: 'achievement', entityId: 1, label: '视觉检测成果', hop: 0, degree: 2 },
      { id: 'demand:1', entityType: 'demand', entityId: 1, label: '视觉检测需求', hop: 1, degree: 2 },
    ],
    edges: [
      {
        id: 'edge:10',
        source: 'achievement:1',
        target: 'demand:1',
        relationType: 'matched_demand',
        relationSource: 'confirmed_fact',
      },
      {
        id: 'edge:11',
        source: 'achievement:1',
        target: 'demand:1',
        relationType: 'cooperates_with',
        relationSource: 'rule_inferred',
      },
    ],
  }

  const g6 = adaptSubgraphToG6(subgraph)
  assert.equal(g6.nodes.length, 2)
  assert.deepEqual(g6.nodes.map((n) => n.id), ['achievement:1', 'demand:1'])
  assert.equal(g6.edges.length, 2)
  assert.notEqual(g6.edges[0].style.curveOffset, 0)
  assert.equal(g6.edges[0].style.curveOffset, -g6.edges[1].style.curveOffset)
})

test('computeNodeSize bounds hub nodes logarithmically and mergeSubgraphs deduplicates incremental expansion', () => {
  const smallSize = computeNodeSize({ hop: 1, degree: 1, importance: 0.1 })
  const hubSize = computeNodeSize({ hop: 1, degree: 10000, importance: 1.0 })
  assert.ok(hubSize <= 92)
  assert.ok(hubSize > smallSize)

  const merged = mergeSubgraphs(
    {
      root: 'achievement:1',
      nodes: [{ id: 'achievement:1', entityType: 'achievement', entityId: 1 }],
      edges: [{ id: 'edge:1', source: 'achievement:1', target: 'institution:2' }],
    },
    {
      root: 'institution:2',
      nodes: [
        { id: 'achievement:1', entityType: 'achievement', entityId: 1 },
        { id: 'institution:2', entityType: 'institution', entityId: 2 },
      ],
      edges: [
        { id: 'edge:1', source: 'achievement:1', target: 'institution:2' },
        { id: 'edge:2', source: 'institution:2', target: 'demand:3' },
      ],
    },
  )
  assert.equal(merged.nodes.length, 2)
  assert.equal(merged.edges.length, 2)
})
