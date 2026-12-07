import { EDGE_SOURCE_META, getEntityMeta, getRelationLabel } from './graphConstants.js'

function clamp(val, min, max) {
  return Math.max(min, Math.min(max, val))
}

/**
 * Deterministic log-degree node diameter formula:
 * Prevents high-degree hub institutions from inflating across the canvas.
 */
export function computeNodeSize(node, { isFocus = false, isSelected = false } = {}) {
  const hop = Number(node.hop ?? 1)
  const degree = Math.max(0, Number(node.degree ?? 0))
  const importance = Math.max(0, Number(node.importance ?? 0))
  const baseRadius = hop === 0 ? 28 : hop === 1 ? 19 : 14
  const focusBonus = isFocus ? 8 : isSelected ? 4 : 0
  const radius = clamp(
    baseRadius + 4.2 * Math.log(1 + degree) + 6.0 * importance + focusBonus,
    14,
    46,
  )
  return Math.round(radius * 2)
}

export function truncateLabel(text, maxLen = 14) {
  const s = String(text || '').trim()
  if (!s) return ''
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s
}

/**
 * Normalizes backend subgraph/neighbors payload into G6 v5 `{ nodes, edges }`
 * while preserving real entity metadata, multi-edge curve offsets, and deduplication.
 */
export function adaptSubgraphToG6(
  subgraph,
  {
    focusNodeId = null,
    selectedNodeId = null,
    selectedEdgeId = null,
    highlightNodeIds = new Set(),
    highlightEdgeIds = new Set(),
    hiddenNodeIds = new Set(),
    relationFilter = '',
  } = {},
) {
  if (!subgraph) return { nodes: [], edges: [] }

  const rawNodes = Array.isArray(subgraph.nodes) ? subgraph.nodes : []
  const rawEdges = Array.isArray(subgraph.edges) ? subgraph.edges : []
  const rootId = focusNodeId || subgraph.root || (subgraph.startNode ? `${subgraph.startNode.entityType}:${subgraph.startNode.entityId}` : null)

  // Filter edges first if relationFilter is active
  const visibleRawEdges = rawEdges.filter((e) => {
    if (relationFilter && e.relationType !== relationFilter) return false
    const src = e.source || `${e.srcType}:${e.srcId}`
    const dst = e.target || `${e.dstType}:${e.dstId}`
    if (hiddenNodeIds.has(src) || hiddenNodeIds.has(dst)) return false
    return true
  })

  // Count pair multiplicity for parallel-edge curve offset
  const pairCounts = new Map()
  for (const e of visibleRawEdges) {
    const src = e.source || `${e.srcType}:${e.srcId}`
    const dst = e.target || `${e.dstType}:${e.dstId}`
    const pairKey = src < dst ? `${src}|${dst}` : `${dst}|${src}`
    pairCounts.set(pairKey, (pairCounts.get(pairKey) || 0) + 1)
  }
  const pairIndex = new Map()

  const seenEdges = new Set()
  const g6Edges = []
  for (const e of visibleRawEdges) {
    const src = e.source || `${e.srcType}:${e.srcId}`
    const dst = e.target || `${e.dstType}:${e.dstId}`
    const eid = String(e.id || `${src}-${e.relationType}->${dst}`)
    if (seenEdges.has(eid)) continue
    seenEdges.add(eid)

    const pairKey = src < dst ? `${src}|${dst}` : `${dst}|${src}`
    const totalMulti = pairCounts.get(pairKey) || 1
    const idx = pairIndex.get(pairKey) || 0
    pairIndex.set(pairKey, idx + 1)
    const curveOffset = totalMulti > 1 ? (idx - (totalMulti - 1) / 2) * 26 : 0

    const srcMeta = EDGE_SOURCE_META[e.relationSource] || EDGE_SOURCE_META.confirmed_fact
    const isHighlighted = highlightEdgeIds.has(eid) || selectedEdgeId === eid
    const relLabel = getRelationLabel(e.relationType, e.relationLabel)

    g6Edges.push({
      id: eid,
      source: src,
      target: dst,
      data: {
        ...e,
        id: eid,
        source: src,
        target: dst,
        relationLabel: relLabel,
      },
      style: {
        stroke: isHighlighted ? '#0868F5' : srcMeta.stroke,
        lineWidth: isHighlighted ? 3 : srcMeta.lineWidth,
        lineDash: e.isAiCandidate ? [4, 4] : srcMeta.lineDash,
        endArrow: true,
        curveOffset,
        labelText: relLabel,
        labelFontSize: 10,
        labelFill: isHighlighted ? '#0645E6' : '#475E88',
        labelBackground: true,
        labelBackgroundFill: 'rgba(255,255,255,0.88)',
        labelBackgroundPadding: [2, 5],
        labelBackgroundRadius: 4,
      },
    })
  }

  const seenNodes = new Set()
  const hasHighlightSet = highlightNodeIds.size > 0
  const g6Nodes = []
  for (const n of rawNodes) {
    const nid = String(n.id || `${n.entityType}:${n.entityId}`)
    if (hiddenNodeIds.has(nid) || seenNodes.has(nid)) continue
    seenNodes.add(nid)

    const meta = getEntityMeta(n.entityType)
    const isFocus = nid === rootId
    const isSelected = nid === selectedNodeId
    const isHighlighted = highlightNodeIds.has(nid)
    const size = computeNodeSize(n, { isFocus, isSelected })
    const hop = Number(n.hop ?? (isFocus ? 0 : 1))
    const dimmed = hasHighlightSet && !isHighlighted && !isFocus

    g6Nodes.push({
      id: nid,
      data: {
        ...n,
        id: nid,
        typeLabel: meta.label,
        shortTypeLabel: meta.shortLabel,
        typeColor: meta.color,
      },
      style: {
        size,
        fill: isFocus ? '#1677FF' : hop >= 2 ? meta.fillSoft : meta.color,
        stroke: isSelected || isHighlighted ? '#0645E6' : isFocus ? '#93C5FD' : meta.stroke,
        lineWidth: isSelected || isFocus ? 4 : isHighlighted ? 3 : 2,
        shadowColor: isFocus || isSelected ? 'rgba(22, 119, 255, 0.35)' : 'rgba(15, 23, 42, 0.12)',
        shadowBlur: isFocus || isSelected ? 18 : 6,
        opacity: dimmed ? 0.35 : 1,
        labelText: truncateLabel(n.label || nid, isFocus ? 18 : 13),
        labelPlacement: isFocus ? 'center' : 'bottom',
        labelFill: isFocus ? '#FFFFFF' : '#101D3B',
        labelFontSize: isFocus ? 12 : hop === 1 ? 11 : 10,
        labelFontWeight: isFocus ? 600 : 500,
        labelOffsetY: isFocus ? 0 : 6,
        iconText: isFocus ? '' : meta.iconGlyph,
        iconFill: hop >= 2 ? meta.color : '#FFFFFF',
        iconFontSize: Math.round(size * 0.38),
      },
    })
  }

  return { nodes: g6Nodes, edges: g6Edges }
}

/**
 * Merges newly expanded 1-hop subgraph into the current subgraph without duplicating nodes/edges.
 */
export function mergeSubgraphs(current, incoming) {
  if (!current) return incoming
  if (!incoming) return current

  const nodeMap = new Map()
  for (const n of current.nodes || []) {
    nodeMap.set(String(n.id || `${n.entityType}:${n.entityId}`), n)
  }
  for (const n of incoming.nodes || []) {
    const nid = String(n.id || `${n.entityType}:${n.entityId}`)
    if (!nodeMap.has(nid)) {
      nodeMap.set(nid, n)
    }
  }

  const edgeMap = new Map()
  for (const e of current.edges || []) {
    edgeMap.set(String(e.id), e)
  }
  for (const e of incoming.edges || []) {
    const eid = String(e.id)
    if (!edgeMap.has(eid)) {
      edgeMap.set(eid, e)
    }
  }

  const nodes = Array.from(nodeMap.values())
  const edges = Array.from(edgeMap.values())
  return {
    ...current,
    nodes,
    edges,
    meta: {
      ...(current.meta || {}),
      nodeCount: nodes.length,
      edgeCount: edges.length,
      truncated: Boolean(current.meta?.truncated || incoming.meta?.truncated),
    },
  }
}
