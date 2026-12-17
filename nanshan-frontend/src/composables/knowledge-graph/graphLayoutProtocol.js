/**
 * v2：布局结果改为与屏幕尺寸无关的世界坐标（见 LAYOUT_WORLD_*）。
 * 版本变化会使旧的位置缓存键失效，避免不同坐标语义被错误复用。
 */
export const LAYOUT_PROTOCOL_VERSION = 2

/** Worker 布局使用固定世界坐标参考尺寸，与具体视口解耦（§6.2 世界坐标与布局缓存） */
export const LAYOUT_WORLD_WIDTH = 1000
export const LAYOUT_WORLD_HEIGHT = 800

export const LAYOUT_STATUS = {
  QUEUED: 'queued',
  RUNNING: 'running',
  CANCELLED: 'cancelled',
  COMPLETED: 'completed',
  FAILED: 'failed',
}

function fnv1a(str) {
  let h = 2166136261
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return (h >>> 0).toString(36)
}

export function computeGraphSignature(nodes = [], edges = [], centerId = '', layoutType = 'force') {
  const nIds = nodes.map((n) => String(n?.id ?? '')).sort().join(',')
  const eIds = edges.map((e) => `${e?.source ?? ''}->${e?.target ?? ''}`).sort().join(',')
  return `${layoutType}:${centerId || ''}:${nodes.length}:${edges.length}:${fnv1a(nIds)}:${fnv1a(eIds)}`
}

export function stripReactiveGraphForWorker(nodes = [], edges = [], initialPositions = null) {
  const cleanNodes = nodes.map((n) => {
    const id = String(n.id)
    const cached = initialPositions instanceof Map ? initialPositions.get(id) : initialPositions?.[id]
    const x = cached?.x ?? n?.style?.x
    const y = cached?.y ?? n?.style?.y
    return {
      id,
      size: Number(n?.style?.size || 38),
      x: Number.isFinite(x) ? Number(x) : undefined,
      y: Number.isFinite(y) ? Number(y) : undefined,
    }
  })
  const cleanEdges = edges.map((e) => ({
    source: String(e.source),
    target: String(e.target),
  }))
  return { nodes: cleanNodes, edges: cleanEdges }
}

export function encodePositionsToFloat32(nodes = [], posMap) {
  const buf = new Float32Array(nodes.length * 2)
  for (let i = 0; i < nodes.length; i += 1) {
    const p = posMap.get(String(nodes[i].id))
    buf[i * 2] = p && Number.isFinite(p.x) ? p.x : 0
    buf[i * 2 + 1] = p && Number.isFinite(p.y) ? p.y : 0
  }
  return buf
}

export function decodePositionsFromFloat32(nodes = [], float32) {
  const map = new Map()
  if (!float32) return map
  for (let i = 0; i < nodes.length; i += 1) {
    const x = float32[i * 2]
    const y = float32[i * 2 + 1]
    if (Number.isFinite(x) && Number.isFinite(y)) {
      map.set(String(nodes[i].id), { x, y })
    }
  }
  return map
}

/**
 * 以 centerId 为 0 跳的真实拓扑跳数（BFS），Worker 与主线程回退共用。
 * 所有拓扑均来源于真实返回的节点与边。
 */
export function computeHopMap(nodes = [], edges = [], centerId = null) {
  const hops = new Map()
  if (!centerId) {
    for (const n of nodes) hops.set(String(n.id), 1)
    return hops
  }
  const adjacency = new Map()
  for (const n of nodes) adjacency.set(String(n.id), [])
  for (const e of edges) {
    const s = String(e.source)
    const t = String(e.target)
    if (adjacency.has(s) && adjacency.has(t)) {
      adjacency.get(s).push(t)
      adjacency.get(t).push(s)
    }
  }
  const root = String(centerId)
  hops.set(root, 0)
  const queue = [root]
  while (queue.length) {
    const cur = queue.shift()
    const curHop = hops.get(cur)
    for (const next of adjacency.get(cur) || []) {
      if (!hops.has(next)) {
        hops.set(next, curHop + 1)
        queue.push(next)
      }
    }
  }
  for (const n of nodes) {
    const id = String(n.id)
    if (!hops.has(id)) hops.set(id, 3)
  }
  return hops
}
