import test from 'node:test'
import assert from 'node:assert/strict'
import {
  DEFAULT_VIEWPORT_PADDING,
  SINGLE_NODE_MAX_SCALE,
  captureViewportSnapshot,
  clampScale,
  computeFitScale,
  computeGraphBounds,
  isUsableSize,
  resolveLodLevel,
  resolveResizeAction,
  shouldShowNodeLabel,
} from '../src/utils/knowledge-graph/graphViewportMath.js'

function node(id, x, y, size = 38, extra = {}) {
  return { id, style: { x, y, size }, ...extra }
}

test('computeGraphBounds covers radius, label space and hidden/non-finite nodes', () => {
  const nodes = [
    node('a:1', 0, 0, 40),
    node('a:2', 200, 100, 20),
    node('hidden:1', 9999, 9999, 40),
    { id: 'bad:1', style: { x: NaN, y: 10, size: 30 } },
    { id: 'bad:2', style: { x: 10 } },
  ]
  const bounds = computeGraphBounds(nodes, { hiddenNodeIds: new Set(['hidden:1']) })
  assert.equal(bounds.empty, false)
  assert.equal(bounds.counted, 2)
  assert.equal(bounds.skippedHidden, 1)
  assert.equal(bounds.skippedNonFinite, 2)
  // 节点 1：x ∈ [-20-6-26, 20+6+26] = [-52, 52]
  assert.ok(bounds.minX <= -52 && bounds.minX >= -53)
  assert.ok(bounds.maxX >= 200 + 10 + 6 + 26)
  assert.ok(bounds.height > 0)
})

test('computeGraphBounds handles empty graph', () => {
  const bounds = computeGraphBounds([])
  assert.equal(bounds.empty, true)
  assert.equal(bounds.counted, 0)
  assert.equal(computeFitScale(bounds, { width: 800, height: 600 }), null)
})

test('computeGraphBounds marks single node and keeps zero-size bounds usable', () => {
  const bounds = computeGraphBounds([node('a:1', 10, 10, 30)])
  assert.equal(bounds.single, true)
  assert.equal(bounds.centerX, 10)
  assert.equal(bounds.centerY, 10)
})

test('computeFitScale: standard fit is min of both axes', () => {
  const bounds = computeGraphBounds([node('a:1', 0, 0), node('a:2', 400, 0)])
  const scale = computeFitScale(bounds, { width: 800, height: 600 })
  // 宽向：(800-88) / boundsWidth，高向：(600-88) / boundsHeight
  const availableW = 800 - DEFAULT_VIEWPORT_PADDING.left - DEFAULT_VIEWPORT_PADDING.right
  const availableH = 600 - DEFAULT_VIEWPORT_PADDING.top - DEFAULT_VIEWPORT_PADDING.bottom
  const expected = Math.min(availableW / Math.max(bounds.width, 24), availableH / Math.max(bounds.height, 24))
  assert.ok(Math.abs(scale - expected) < 1e-6)
})

test('computeFitScale: single node never overscales', () => {
  const bounds = computeGraphBounds([node('a:1', 0, 0, 24)])
  const scale = computeFitScale(bounds, { width: 2400, height: 1400 })
  assert.ok(scale <= SINGLE_NODE_MAX_SCALE)
  assert.ok(scale <= 2.2)
})

test('computeFitScale: tiny bounds do not explode', () => {
  const bounds = computeGraphBounds([node('a:1', 5, 5, 24), node('a:2', 6, 6, 24)])
  const scale = computeFitScale(bounds, { width: 1600, height: 900 })
  assert.ok(scale <= 2.2)
})

test('computeFitScale: invalid or hidden container returns null', () => {
  const bounds = computeGraphBounds([node('a:1', 0, 0)])
  assert.equal(computeFitScale(bounds, { width: 0, height: 600 }), null)
  assert.equal(computeFitScale(bounds, { width: 800, height: 10 }), null)
  assert.equal(computeFitScale(bounds, { width: NaN, height: NaN }), null)
})

test('computeFitScale: narrow window still returns a bounded positive scale', () => {
  const nodes = []
  for (let i = 0; i < 20; i += 1) nodes.push(node(`a:${i}`, i * 60, (i % 5) * 40))
  const bounds = computeGraphBounds(nodes)
  const scale = computeFitScale(bounds, { width: 320, height: 240 })
  assert.ok(scale > 0.08)
  assert.ok(scale <= 2.2)
})

test('clampScale and isUsableSize basics', () => {
  assert.equal(clampScale(99, 0.1, 1), 1)
  assert.equal(clampScale(0.001, 0.1, 1), 0.1)
  assert.equal(clampScale(NaN, 0.1, 1), 0.1)
  assert.equal(isUsableSize(100, 100), true)
  assert.equal(isUsableSize(0, 100), false)
  assert.equal(isUsableSize(100, null), false)
})

test('resolveResizeAction distinguishes ignore / keepCenter / decide', () => {
  assert.equal(resolveResizeAction({ width: 800, height: 600 }, { width: 800, height: 600 }), 'ignore')
  assert.equal(resolveResizeAction({ width: 800, height: 600 }, { width: 0, height: 0 }), 'ignore')
  assert.equal(resolveResizeAction({ width: 800, height: 600 }, { width: 900, height: 600 }), 'keepCenter')
  assert.equal(
    resolveResizeAction({ width: 800, height: 600 }, { width: 1600, height: 900 }, 'fullscreen-enter'),
    'decide',
  )
  assert.equal(
    resolveResizeAction({ width: 1600, height: 900 }, { width: 800, height: 600 }, 'fullscreen-exit'),
    'decide',
  )
  assert.equal(resolveResizeAction({ width: 800, height: 600 }, { width: 700, height: 600 }, 'manual-fit'), 'decide')
})

test('resolveLodLevel has hysteresis to avoid label flicker at thresholds', () => {
  // 进入 2 级需要 0.95，回落需要 < 0.85
  assert.equal(resolveLodLevel({ zoom: 0.96, nodeCount: 40, prevLevel: 1 }), 2)
  assert.equal(resolveLodLevel({ zoom: 0.9, nodeCount: 40, prevLevel: 2 }), 2, '滞回带内保持原级别')
  assert.equal(resolveLodLevel({ zoom: 0.84, nodeCount: 40, prevLevel: 2 }), 1)
  // 0 级 ↔ 1 级同理：进入 0.5 / 回落 0.42
  assert.equal(resolveLodLevel({ zoom: 0.45, nodeCount: 40, prevLevel: 1 }), 1, '滞回带内保持 1 级')
  assert.equal(resolveLodLevel({ zoom: 0.41, nodeCount: 40, prevLevel: 1 }), 0)
  assert.equal(resolveLodLevel({ zoom: 0.45, nodeCount: 40, prevLevel: 0 }), 0, '滞回带内保持 0 级')
  assert.equal(resolveLodLevel({ zoom: 0.55, nodeCount: 40, prevLevel: 0 }), 1)
  // 超大图强制概览
  assert.equal(resolveLodLevel({ zoom: 2, nodeCount: 300, prevLevel: 2 }), 0)
})

test('shouldShowNodeLabel prioritizes evidence / selection over zoom', () => {
  const highlightNodeIds = new Set(['a:1'])
  const evidence = { id: 'a:1', data: { hop: 3 } }
  const selected = { id: 'a:4', data: { hop: 3 } }
  const normal = { id: 'a:2', data: { hop: 2 } }
  const hop1 = { id: 'a:3', data: { hop: 1 } }
  const important = { id: 'a:5', data: { hop: 1, importance: 0.7 } }
  const plain1 = { id: 'a:6', data: { hop: 1, importance: 0.1 } }

  // 证据 / 选中 / hover 在 LOD 0 仍然可读
  assert.equal(shouldShowNodeLabel(evidence, { lodLevel: 0, highlightNodeIds }), true)
  assert.equal(shouldShowNodeLabel(selected, { lodLevel: 0, selectedNodeId: 'a:4' }), true)
  assert.equal(shouldShowNodeLabel(normal, { lodLevel: 0, hoverNodeId: 'a:2' }), true)

  assert.equal(shouldShowNodeLabel(normal, { lodLevel: 0 }), false)
  assert.equal(shouldShowNodeLabel(hop1, { lodLevel: 1 }), true)
  assert.equal(shouldShowNodeLabel(normal, { lodLevel: 1 }), false)
  assert.equal(shouldShowNodeLabel(normal, { lodLevel: 2 }), true)

  // LOD 0 仅保留少量重要节点
  assert.equal(shouldShowNodeLabel(important, { lodLevel: 0 }), true)
  assert.equal(shouldShowNodeLabel(plain1, { lodLevel: 0 }), false)

  assert.equal(shouldShowNodeLabel(null, {}), false)
})

test('captureViewportSnapshot keeps only finite world centers', () => {
  const snap = captureViewportSnapshot({ zoom: 1.25, worldCenter: { x: 10, y: -20 } })
  assert.equal(snap.zoom, 1.25)
  assert.deepEqual(snap.worldCenter, { x: 10, y: -20 })
  const bad = captureViewportSnapshot({ zoom: 'x', worldCenter: { x: NaN, y: 1 } })
  assert.equal(bad.zoom, 1)
  assert.equal(bad.worldCenter, null)
})
