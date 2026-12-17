import { EDGE_SOURCE_META, getEntityMeta, getRelationLabel } from './graphConstants.js'

function clamp(val, min, max) {
  return Math.max(min, Math.min(max, val))
}

/**
 * 确定性节点尺寸体系（直径 px，§7.1 节点层级）：
 * - 探索中心：48～64px
 * - 重要一跳：30～42px（度数 / 重要度提升）
 * - 普通一跳：24～32px
 * - 二跳及更远：16～26px
 * 防止高度数枢纽机构在画布上无限膨胀，也防止外围节点退化为不可读的小点。
 */
export function computeNodeSize(node, { isFocus = false, isSelected = false } = {}) {
  const hop = Number(node.hop ?? 1)
  const degree = Math.max(0, Number(node.degree ?? 0))
  const importance = Math.max(0, Number(node.importance ?? 0))
  const focusBonus = isFocus ? 2 : isSelected ? 1.5 : 0
  let radius
  if (hop === 0) {
    radius = clamp(26 + 3.0 * Math.log(1 + degree) + 3.0 * importance + focusBonus, 24, 32)
  } else if (hop === 1) {
    radius = clamp(13 + 3.2 * Math.log(1 + degree) + 5.0 * importance + focusBonus, 12, 21)
  } else if (hop === 2) {
    radius = clamp(9 + 2.6 * Math.log(1 + degree) + 4.0 * importance + focusBonus, 8, 13)
  } else {
    radius = clamp(8 + 2.2 * Math.log(1 + degree) + 3.0 * importance, 8, 12)
  }
  return Math.round(radius * 2)
}

/**
 * 按 Unicode 字符边界截断（不切开代理对 / 组合字符序列）。
 */
export function truncateLabel(text, maxLen = 14) {
  const s = String(text || '').trim()
  if (!s) return ''
  const chars = Array.from(s)
  if (chars.length <= maxLen) return s
  return `${chars.slice(0, Math.max(1, maxLen - 1)).join('')}…`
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

  // Filter edges first if relationFilter is active.
  // 悬空边（任一端点不在节点集合中）防御性丢弃：单条坏边不应让整个画布渲染失败。
  const knownNodeIds = new Set(
    rawNodes.map((n) => String(n.id || `${n.entityType}:${n.entityId}`)),
  )
  const visibleRawEdges = rawEdges.filter((e) => {
    if (relationFilter && e.relationType !== relationFilter) return false
    const src = e.source || `${e.srcType}:${e.srcId}`
    const dst = e.target || `${e.dstType}:${e.dstId}`
    if (hiddenNodeIds.has(src) || hiddenNodeIds.has(dst)) return false
    if (!knownNodeIds.has(src) || !knownNodeIds.has(dst)) return false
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
        // 中心节点：内部仅显示图标，成果名称展示在节点外（超长名称合理截断，点击查看完整名称）
        labelText: truncateLabel(n.label || nid, isFocus ? 16 : 13),
        labelPlacement: 'bottom',
        labelFill: isFocus ? '#0B3E93' : '#101D3B',
        labelFontSize: isFocus ? 12 : hop === 1 ? 11 : 10,
        labelFontWeight: isFocus ? 600 : 500,
        labelOffsetY: 4,
        labelBackground: true,
        labelBackgroundFill: isFocus ? 'rgba(238, 245, 255, 0.95)' : 'rgba(255, 255, 255, 0.86)',
        labelBackgroundPadding: [2, 6],
        labelBackgroundRadius: 4,
        iconText: meta.iconGlyph,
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
