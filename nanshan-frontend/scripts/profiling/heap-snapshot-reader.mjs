/**
 * Chromium V8 Heap Snapshot dynamic parser & retainer path analyzer.
 * Reads field offsets dynamically from `snapshot.meta` so it never hardcodes
 * Chromium-version-specific node/edge layouts.
 */

export function parseHeapSnapshot(rawInput) {
  const raw = typeof rawInput === 'string' ? JSON.parse(rawInput) : rawInput
  const meta = raw?.snapshot?.meta
  if (!meta) throw new Error('Invalid V8 heap snapshot: missing snapshot.meta')

  const nodeFields = meta.node_fields || []
  const nodeStride = nodeFields.length
  const nodeTypeIdx = nodeFields.indexOf('type')
  const nodeNameIdx = nodeFields.indexOf('name')
  const nodeIdIdx = nodeFields.indexOf('id')
  const nodeSelfSizeIdx = nodeFields.indexOf('self_size')
  const nodeEdgeCountIdx = nodeFields.indexOf('edge_count')
  const nodeDetachedIdx = nodeFields.indexOf('detachedness')
  const nodeTypes = meta.node_types?.[nodeTypeIdx] || []

  const edgeFields = meta.edge_fields || []
  const edgeStride = edgeFields.length
  const edgeTypeIdx = edgeFields.indexOf('type')
  const edgeNameOrIdx = edgeFields.indexOf('name_or_index')
  const edgeToNodeIdx = edgeFields.indexOf('to_node')
  const edgeTypes = meta.edge_types?.[edgeTypeIdx] || []

  const nodes = raw.nodes || []
  const edges = raw.edges || []
  const strings = raw.strings || []
  const nodeCount = Math.floor(nodes.length / nodeStride)

  return {
    raw,
    nodes,
    edges,
    strings,
    nodeCount,
    nodeStride,
    nodeTypeIdx,
    nodeNameIdx,
    nodeIdIdx,
    nodeSelfSizeIdx,
    nodeEdgeCountIdx,
    nodeDetachedIdx,
    nodeTypes,
    edgeStride,
    edgeTypeIdx,
    edgeNameOrIdx,
    edgeToNodeIdx,
    edgeTypes,
  }
}

function classifyCategory(typeName, name, detachedness) {
  if ((detachedness && detachedness > 0) || name.startsWith('Detached ')) return 'detached_dom'
  if (name.includes('EventListener') || name === 'EventListener') return 'event_listener'
  if (name.startsWith('HTMLCanvasElement') || name.includes('CanvasRenderingContext')) return 'canvas'
  if (
    name === 'Graph' ||
    name === 'Shortcut' ||
    name === 'BehaviorController' ||
    name === 'ExtensionController' ||
    name === 'Minimap' ||
    name === 'ZoomCanvas' ||
    name === 'DragCanvas' ||
    name === 'DragElement' ||
    name === 'HoverActivate'
  ) {
    return 'g6_object'
  }
  if (name.startsWith('HTML') || name.startsWith('SVG') || name.startsWith('blink::') || name === 'Text' || name === 'Comment') {
    return 'dom_or_blink'
  }
  if (name.includes('Vue') || name === 'ReactiveEffect' || name === 'EffectScope') return 'vue_runtime'
  if (typeName === 'closure') return 'closure'
  return 'other'
}

export function summarizeHeapSnapshot(parsed) {
  const {
    nodes,
    strings,
    nodeCount,
    nodeStride,
    nodeTypeIdx,
    nodeNameIdx,
    nodeSelfSizeIdx,
    nodeDetachedIdx,
    nodeTypes,
  } = parsed

  const byName = new Map()
  const byCategory = new Map()
  let totalSelfBytes = 0

  for (let i = 0; i < nodeCount; i += 1) {
    const off = i * nodeStride
    const typeName = nodeTypes[nodes[off + nodeTypeIdx]] || 'unknown'
    const name = strings[nodes[off + nodeNameIdx]] || '(unnamed)'
    const selfSize = nodes[off + nodeSelfSizeIdx] || 0
    const detachedness = nodeDetachedIdx >= 0 ? nodes[off + nodeDetachedIdx] : 0
    totalSelfBytes += selfSize

    const cat = classifyCategory(typeName, name, detachedness)
    const catRec = byCategory.get(cat) || { count: 0, selfBytes: 0 }
    catRec.count += 1
    catRec.selfBytes += selfSize
    byCategory.set(cat, catRec)

    if (typeName === 'object' || typeName === 'native' || typeName === 'closure' || cat !== 'other') {
      const key = `${cat}::${name}`
      const rec = byName.get(key) || { category: cat, name, count: 0, selfBytes: 0, sampleNodeIndex: i }
      rec.count += 1
      rec.selfBytes += selfSize
      byName.set(key, rec)
    }
  }

  return {
    nodeCount,
    totalSelfBytes,
    categories: Object.fromEntries(byCategory),
    byName,
  }
}

/**
 * Build reverse strong-reference adjacency (excluding weak edges) and find
 * shortest retainer paths from a target nodeIndex to GC roots.
 */
export function findRetainerPaths(parsed, targetNodeIndices, { maxDepth = 10, maxPathsPerTarget = 2 } = {}) {
  const {
    nodes,
    edges,
    strings,
    nodeCount,
    nodeStride,
    nodeTypeIdx,
    nodeNameIdx,
    nodeEdgeCountIdx,
    nodeTypes,
    edgeStride,
    edgeTypeIdx,
    edgeNameOrIdx,
    edgeToNodeIdx,
    edgeTypes,
  } = parsed

  // Build reverse strong edges: childNodeIdx -> [{ parentIdx, edgeType, edgeLabel }]
  const reverseAdj = Array.from({ length: nodeCount }, () => [])
  const rootIndices = new Set()

  let edgeCursor = 0
  for (let i = 0; i < nodeCount; i += 1) {
    const off = i * nodeStride
    const typeName = nodeTypes[nodes[off + nodeTypeIdx]] || ''
    const name = strings[nodes[off + nodeNameIdx]] || ''
    if (typeName === 'synthetic' && (name.includes('GC roots') || name === '(GC roots)')) {
      rootIndices.add(i)
    }
    const edgeCount = nodes[off + nodeEdgeCountIdx] || 0
    for (let e = 0; e < edgeCount; e += 1) {
      const eOff = edgeCursor * edgeStride
      edgeCursor += 1
      const eType = edgeTypes[edges[eOff + edgeTypeIdx]] || 'unknown'
      if (eType === 'weak') continue
      const toNodeOffset = edges[eOff + edgeToNodeIdx]
      const toIdx = Math.floor(toNodeOffset / nodeStride)
      if (toIdx >= 0 && toIdx < nodeCount) {
        const rawLabel = edges[eOff + edgeNameOrIdx]
        const label = eType === 'element' ? `[${rawLabel}]` : String(strings[rawLabel] ?? rawLabel)
        reverseAdj[toIdx].push({ parentIdx: i, edgeType: eType, label })
      }
    }
  }

  const nodeLabel = (idx) => {
    const off = idx * nodeStride
    const typeName = nodeTypes[nodes[off + nodeTypeIdx]] || ''
    const name = strings[nodes[off + nodeNameIdx]] || ''
    return `${typeName}:${name}`
  }

  const results = []
  for (const startIdx of targetNodeIndices) {
    if (startIdx == null || startIdx < 0 || startIdx >= nodeCount) continue
    const queue = [{ idx: startIdx, path: [nodeLabel(startIdx)] }]
    const visited = new Set([startIdx])
    const foundPaths = []

    while (queue.length > 0 && foundPaths.length < maxPathsPerTarget) {
      const cur = queue.shift()
      if (cur.path.length > maxDepth) continue
      if (rootIndices.has(cur.idx) || cur.idx === 0) {
        foundPaths.push([...cur.path].reverse().join(' -> '))
        continue
      }
      const parents = reverseAdj[cur.idx] || []
      for (let p = 0; p < Math.min(parents.length, 6); p += 1) {
        const { parentIdx, edgeType, label } = parents[p]
        if (visited.has(parentIdx)) continue
        visited.add(parentIdx)
        queue.push({
          idx: parentIdx,
          path: [...cur.path, `(${edgeType}:${label}) ${nodeLabel(parentIdx)}`],
        })
      }
    }
    results.push({
      target: nodeLabel(startIdx),
      paths: foundPaths.length ? foundPaths : ['(no strong path found within maxDepth)'],
    })
  }
  return results
}

export function diffHeapSnapshots(rawBefore, rawAfter) {
  const parsedBefore = parseHeapSnapshot(rawBefore)
  const parsedAfter = parseHeapSnapshot(rawAfter)
  const sumBefore = summarizeHeapSnapshot(parsedBefore)
  const sumAfter = summarizeHeapSnapshot(parsedAfter)

  const growth = []
  for (const [key, afterRec] of sumAfter.byName.entries()) {
    const beforeRec = sumBefore.byName.get(key)
    const countDelta = afterRec.count - (beforeRec?.count || 0)
    const bytesDelta = afterRec.selfBytes - (beforeRec?.selfBytes || 0)
    if (countDelta > 0) {
      growth.push({
        category: afterRec.category,
        name: afterRec.name,
        beforeCount: beforeRec?.count || 0,
        afterCount: afterRec.count,
        countDelta,
        selfBytesDelta: bytesDelta,
        sampleNodeIndex: afterRec.sampleNodeIndex,
      })
    }
  }

  growth.sort((a, b) => b.countDelta - a.countDelta || b.selfBytesDelta - a.selfBytesDelta)
  const top20 = growth.slice(0, 20)
  const suspiciousIndices = top20
    .filter((g) => g.category === 'detached_dom' || g.category === 'event_listener' || g.category === 'dom_or_blink' || g.category === 'g6_object')
    .slice(0, 6)
    .map((g) => g.sampleNodeIndex)

  const retainerPaths = findRetainerPaths(parsedAfter, suspiciousIndices)

  return {
    beforeNodeCount: sumBefore.nodeCount,
    afterNodeCount: sumAfter.nodeCount,
    beforeCategories: sumBefore.categories,
    afterCategories: sumAfter.categories,
    top20Growing: top20.map(({ sampleNodeIndex: _ignored, ...rest }) => rest),
    retainerPaths,
  }
}
