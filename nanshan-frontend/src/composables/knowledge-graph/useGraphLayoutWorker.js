import { forceCenter, forceCollide, forceLink, forceManyBody, forceRadial, forceSimulation } from 'd3-force'
import {
  LAYOUT_PROTOCOL_VERSION,
  LAYOUT_STATUS,
  computeHopMap,
  decodePositionsFromFloat32,
  stripReactiveGraphForWorker,
} from './graphLayoutProtocol.js'

let nextTaskId = 1

/**
 * Bounded time-sliced main-thread fallback (<= 10ms per slice) when Web Worker is unavailable.
 * 与 Worker 实现保持一致：跳数分环确定性初始位置 + 弱径向约束（§6.3）。
 */
export async function runTimeSlicedForceFallback(
  { nodes = [], edges = [], centerId = null, layoutOptions = {}, maxIterations = 90, width = 800, height = 600 },
  isCancelled = () => false,
) {
  const start = performance.now()
  const cx = width / 2
  const cy = height / 2
  const hops = computeHopMap(nodes, edges, centerId)
  const goldenAngle = Math.PI * (3 - Math.sqrt(5))
  const perHopIndex = new Map()
  const simNodes = nodes.map((n) => {
    const id = String(n.id)
    if (Number.isFinite(n.x) && Number.isFinite(n.y)) {
      return { id, size: n.size || 38, x: n.x, y: n.y }
    }
    if (centerId && id === String(centerId)) {
      return { id, size: n.size || 38, x: cx, y: cy, fx: cx, fy: cy, hop: 0 }
    }
    const hop = hops.get(id) ?? 1
    const idx = perHopIndex.get(hop) || 0
    perHopIndex.set(hop, idx + 1)
    const angle = idx * goldenAngle + hop * 0.9
    const radius = Math.min(width, height) * 0.16 + hop * Math.min(width, height) * 0.13
    return { id, size: n.size || 38, x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius, hop }
  })
  const simEdges = edges.map((e) => ({ source: e.source, target: e.target }))

  const sim = forceSimulation(simNodes)
    .force('link', forceLink(simEdges).id((d) => d.id).distance(layoutOptions.linkDistance || 135).strength(layoutOptions.linkStrength ?? 0.7))
    .force('charge', forceManyBody().strength(layoutOptions.manyBodyStrength ?? -240))

  if (!centerId) {
    sim.force('center', forceCenter(cx, cy))
  }

  if (layoutOptions.useCollide !== false) {
    sim.force('collide', forceCollide().radius((d) => (d.size || 38) / 2 + 18).strength(0.85))
  }

  const hopConstraint = layoutOptions.hopConstraint
  if (hopConstraint && hopConstraint.enabled !== false && centerId) {
    const baseRadius = hopConstraint.baseRadius ?? Math.min(width, height) * 0.16
    const hopSpacing = hopConstraint.hopSpacing ?? Math.min(width, height) * 0.13
    const strength = hopConstraint.strength ?? 0.055
    sim.force(
      'radial',
      forceRadial((d) => baseRadius + (hops.get(String(d.id)) ?? 1) * hopSpacing, cx, cy).strength(strength),
    )
  }

  if (layoutOptions.alphaDecay) sim.alphaDecay(layoutOptions.alphaDecay)
  if (layoutOptions.alphaMin) sim.alphaMin(layoutOptions.alphaMin)
  if (layoutOptions.velocityDecay) sim.velocityDecay(layoutOptions.velocityDecay)
  sim.stop()

  let iter = 0
  while (iter < maxIterations) {
    if (isCancelled()) {
      sim.stop()
      return { status: LAYOUT_STATUS.CANCELLED, positions: null, elapsedMs: performance.now() - start }
    }
    const sliceStart = performance.now()
    while (iter < maxIterations && performance.now() - sliceStart < 10) {
      sim.tick()
      iter += 1
      if (sim.alpha() <= sim.alphaMin()) break
    }
    if (sim.alpha() <= sim.alphaMin()) break
    await new Promise((r) => setTimeout(r, 0))
  }
  sim.stop()
  if (isCancelled()) {
    return { status: LAYOUT_STATUS.CANCELLED, positions: null, elapsedMs: performance.now() - start }
  }
  const posMap = new Map()
  for (const n of simNodes) {
    posMap.set(String(n.id), { x: n.x, y: n.y })
  }
  return {
    status: LAYOUT_STATUS.COMPLETED,
    positions: posMap,
    iterations: iter,
    elapsedMs: Number((performance.now() - start).toFixed(2)),
    usedWorker: false,
  }
}

export function useGraphLayoutWorker({ createWorker } = {}) {
  let worker = null
  let disposed = false
  let activeTaskId = 0
  let activeGeneration = 0
  let workerFailed = false
  const pending = new Map()

  function ensureWorker() {
    if (disposed || workerFailed) return null
    if (worker) return worker
    if (typeof createWorker === 'function') {
      worker = createWorker()
    } else if (typeof Worker === 'function') {
      worker = new Worker(new URL('../../workers/knowledgeGraphLayout.worker.js', import.meta.url), {
        type: 'module',
      })
    } else {
      return null
    }
    worker.onmessage = (evt) => {
      const msg = evt?.data
      if (!msg || msg.version !== LAYOUT_PROTOCOL_VERSION) return
      const entry = pending.get(msg.taskId)
      if (!entry) return
      pending.delete(msg.taskId)
      if (msg.status === LAYOUT_STATUS.COMPLETED && msg.positionsBuffer) {
        const float32 = new Float32Array(msg.positionsBuffer)
        entry.resolve({
          status: LAYOUT_STATUS.COMPLETED,
          positions: decodePositionsFromFloat32(entry.nodes, float32),
          iterations: msg.iterations || 0,
          elapsedMs: msg.elapsedMs || 0,
          usedWorker: true,
        })
      } else if (msg.status === LAYOUT_STATUS.CANCELLED) {
        entry.resolve({ status: LAYOUT_STATUS.CANCELLED, positions: null, elapsedMs: msg.elapsedMs || 0, usedWorker: true })
      } else {
        entry.resolve({ status: LAYOUT_STATUS.FAILED, positions: null, error: msg.error || 'worker_failed', usedWorker: true })
      }
    }
    worker.onerror = () => {
      workerFailed = true
      for (const [, entry] of pending.entries()) {
        entry.resolve({ status: LAYOUT_STATUS.FAILED, positions: null, error: 'worker_error', usedWorker: true })
      }
      pending.clear()
      if (worker) {
        worker.terminate?.()
        worker = null
      }
    }
    return worker
  }

  function cancelActive() {
    if (activeTaskId && pending.has(activeTaskId)) {
      const entry = pending.get(activeTaskId)
      pending.delete(activeTaskId)
      entry.resolve({ status: LAYOUT_STATUS.CANCELLED, positions: null, usedWorker: true })
      if (worker) {
        try {
          worker.postMessage({
            version: LAYOUT_PROTOCOL_VERSION,
            type: 'cancel',
            taskId: activeTaskId,
            graphGeneration: activeGeneration + 1,
          })
        } catch {
          // ignore
        }
      }
    }
  }

  async function computeLayout({
    nodes = [],
    edges = [],
    centerId = null,
    layoutType = 'force',
    layoutOptions = {},
    initialPositions = null,
    maxIterations = 120,
    deadlineMs = 2500,
    width = 800,
    height = 600,
  }) {
    if (disposed) return { status: LAYOUT_STATUS.CANCELLED, positions: null }
    cancelActive()

    const taskId = nextTaskId++
    const graphGeneration = ++activeGeneration
    activeTaskId = taskId

    const clean = stripReactiveGraphForWorker(nodes, edges, initialPositions)
    const w = ensureWorker()
    if (!w) {
      return runTimeSlicedForceFallback(
        {
          nodes: clean.nodes,
          edges: clean.edges,
          centerId,
          layoutOptions,
          maxIterations,
          width,
          height,
        },
        () => disposed || graphGeneration !== activeGeneration,
      )
    }

    const res = await new Promise((resolve) => {
      pending.set(taskId, { resolve, nodes: clean.nodes })
      w.postMessage({
        version: LAYOUT_PROTOCOL_VERSION,
        type: 'layout',
        taskId,
        graphGeneration,
        nodes: clean.nodes,
        edges: clean.edges,
        centerId,
        layoutType,
        layoutOptions,
        maxIterations,
        deadlineMs,
        width,
        height,
      })
    })

    if (res.status === LAYOUT_STATUS.FAILED && !disposed && graphGeneration === activeGeneration) {
      return runTimeSlicedForceFallback(
        {
          nodes: clean.nodes,
          edges: clean.edges,
          centerId,
          layoutOptions,
          maxIterations,
          width,
          height,
        },
        () => disposed || graphGeneration !== activeGeneration,
      )
    }
    return res
  }

  function dispose() {
    disposed = true
    cancelActive()
    pending.clear()
    if (worker) {
      worker.terminate?.()
      worker = null
    }
  }

  return {
    computeLayout,
    cancelActive,
    dispose,
    hasWorker: () => Boolean(worker),
  }
}
