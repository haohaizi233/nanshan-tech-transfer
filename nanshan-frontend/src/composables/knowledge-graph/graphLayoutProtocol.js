export const LAYOUT_PROTOCOL_VERSION = 1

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
