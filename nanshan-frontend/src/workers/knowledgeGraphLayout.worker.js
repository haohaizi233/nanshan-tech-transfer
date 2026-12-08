import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation } from 'd3-force'
import { LAYOUT_PROTOCOL_VERSION, LAYOUT_STATUS } from '../composables/knowledge-graph/graphLayoutProtocol.js'

const cancelledTasks = new Set()
let latestGeneration = 0

function initDeterministicPositions(nodes, centerId, width, height) {
  const cx = width / 2
  const cy = height / 2
  const count = Math.max(1, nodes.length)
  return nodes.map((n, idx) => {
    if (Number.isFinite(n.x) && Number.isFinite(n.y)) {
      return { id: n.id, size: n.size || 38, x: n.x, y: n.y }
    }
    if (centerId && n.id === centerId) {
      return { id: n.id, size: n.size || 38, x: cx, y: cy, fx: cx, fy: cy }
    }
    const angle = (idx / count) * Math.PI * 2
    const radius = Math.min(width, height) * 0.28 * Math.sqrt((idx + 1) / count)
    return {
      id: n.id,
      size: n.size || 38,
      x: cx + Math.cos(angle) * radius,
      y: cy + Math.sin(angle) * radius,
    }
  })
}

async function runCancellableForce(msg) {
  const {
    taskId,
    graphGeneration,
    nodes = [],
    edges = [],
    centerId = null,
    layoutOptions = {},
    maxIterations = 120,
    deadlineMs = 2500,
    width = 800,
    height = 600,
  } = msg

  const start = performance.now()
  if (nodes.length === 0) {
    self.postMessage({
      version: LAYOUT_PROTOCOL_VERSION,
      taskId,
      graphGeneration,
      status: LAYOUT_STATUS.COMPLETED,
      positionsBuffer: new Float32Array(0).buffer,
      iterations: 0,
      elapsedMs: 0,
    })
    return
  }

  const simNodes = initDeterministicPositions(nodes, centerId, width, height)
  const simEdges = edges.map((e) => ({ source: e.source, target: e.target }))

  const sim = forceSimulation(simNodes)
    .force('link', forceLink(simEdges).id((d) => d.id).distance(layoutOptions.linkDistance || 135).strength(layoutOptions.linkStrength ?? 0.7))
    .force('charge', forceManyBody().strength(layoutOptions.manyBodyStrength ?? -240))
    .force('center', forceCenter(width / 2, height / 2))

  if (layoutOptions.useCollide !== false) {
    sim.force('collide', forceCollide().radius((d) => (d.size || 38) / 2 + 18).strength(0.85))
  }
  if (layoutOptions.alphaDecay) sim.alphaDecay(layoutOptions.alphaDecay)
  if (layoutOptions.alphaMin) sim.alphaMin(layoutOptions.alphaMin)
  if (layoutOptions.velocityDecay) sim.velocityDecay(layoutOptions.velocityDecay)

  sim.stop()

  let iterations = 0
  const batchTicks = 16
  while (iterations < maxIterations) {
    if (cancelledTasks.has(taskId) || graphGeneration < latestGeneration) {
      sim.stop()
      self.postMessage({
        version: LAYOUT_PROTOCOL_VERSION,
        taskId,
        graphGeneration,
        status: LAYOUT_STATUS.CANCELLED,
        iterations,
        elapsedMs: Number((performance.now() - start).toFixed(2)),
      })
      return
    }

    const steps = Math.min(batchTicks, maxIterations - iterations)
    for (let i = 0; i < steps; i += 1) {
      sim.tick()
      iterations += 1
      if (sim.alpha() <= sim.alphaMin()) break
    }
    if (sim.alpha() <= sim.alphaMin()) break
    if (performance.now() - start >= deadlineMs) break

    // 让出 Worker 事件循环，使 cancel 消息能立即中断长计算
    await new Promise((r) => setTimeout(r, 0))
  }

  sim.stop()
  if (cancelledTasks.has(taskId) || graphGeneration < latestGeneration) {
    self.postMessage({
      version: LAYOUT_PROTOCOL_VERSION,
      taskId,
      graphGeneration,
      status: LAYOUT_STATUS.CANCELLED,
      iterations,
      elapsedMs: Number((performance.now() - start).toFixed(2)),
    })
    return
  }

  const positions = new Float32Array(simNodes.length * 2)
  for (let i = 0; i < simNodes.length; i += 1) {
    positions[i * 2] = Number.isFinite(simNodes[i].x) ? simNodes[i].x : width / 2
    positions[i * 2 + 1] = Number.isFinite(simNodes[i].y) ? simNodes[i].y : height / 2
  }

  self.postMessage(
    {
      version: LAYOUT_PROTOCOL_VERSION,
      taskId,
      graphGeneration,
      status: LAYOUT_STATUS.COMPLETED,
      positionsBuffer: positions.buffer,
      iterations,
      elapsedMs: Number((performance.now() - start).toFixed(2)),
      convergenceMetrics: { finalAlpha: Number(sim.alpha().toFixed(4)) },
    },
    [positions.buffer],
  )
}

self.onmessage = (evt) => {
  const msg = evt?.data
  if (!msg || msg.version !== LAYOUT_PROTOCOL_VERSION) return
  if (msg.type === 'cancel') {
    if (msg.taskId) cancelledTasks.add(msg.taskId)
    if (msg.graphGeneration && msg.graphGeneration > latestGeneration) {
      latestGeneration = msg.graphGeneration
    }
    return
  }
  if (msg.type === 'layout') {
    if (msg.graphGeneration && msg.graphGeneration > latestGeneration) {
      latestGeneration = msg.graphGeneration
    }
    runCancellableForce(msg).catch((err) => {
      self.postMessage({
        version: LAYOUT_PROTOCOL_VERSION,
        taskId: msg.taskId,
        graphGeneration: msg.graphGeneration,
        status: LAYOUT_STATUS.FAILED,
        error: err?.message || 'Worker layout failed',
      })
    })
  }
}
