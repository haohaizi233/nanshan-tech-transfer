import { forceCenter, forceCollide, forceLink, forceManyBody, forceRadial, forceSimulation } from 'd3-force'
import {
  LAYOUT_PROTOCOL_VERSION,
  LAYOUT_STATUS,
  computeHopMap,
} from '../composables/knowledge-graph/graphLayoutProtocol.js'

const cancelledTasks = new Set()
let latestGeneration = 0

/**
 * 确定性初始位置：
 * - 已有坐标（增量展开 / 缓存）优先复用；
 * - 中心节点固定在布局原点；
 * - 其余节点按跳数分环 + 黄金角分布，保证同一图谱多次运行初始位置一致。
 */
function initDeterministicPositions(nodes, centerId, width, height, hops) {
  const cx = width / 2
  const cy = height / 2
  const goldenAngle = Math.PI * (3 - Math.sqrt(5))
  const perHopIndex = new Map()
  return nodes.map((n) => {
    const id = String(n.id)
    if (Number.isFinite(n.x) && Number.isFinite(n.y)) {
      return { id, size: n.size || 38, x: n.x, y: n.y, hop: hops.get(id) ?? 1 }
    }
    if (centerId && id === String(centerId)) {
      return { id, size: n.size || 38, x: cx, y: cy, fx: cx, fy: cy, hop: 0 }
    }
    const hop = hops.get(id) ?? 1
    const idx = perHopIndex.get(hop) || 0
    perHopIndex.set(hop, idx + 1)
    const angle = idx * goldenAngle + hop * 0.9
    const radius = Math.min(width, height) * 0.16 + hop * Math.min(width, height) * 0.13
    return {
      id,
      size: n.size || 38,
      x: cx + Math.cos(angle) * radius,
      y: cy + Math.sin(angle) * radius,
      hop,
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

  const hops = computeHopMap(nodes, edges, centerId)
  const simNodes = initDeterministicPositions(nodes, centerId, width, height, hops)
  const simEdges = edges.map((e) => ({ source: e.source, target: e.target }))

  const sim = forceSimulation(simNodes)
    .force('link', forceLink(simEdges).id((d) => d.id).distance(layoutOptions.linkDistance || 135).strength(layoutOptions.linkStrength ?? 0.7))
    .force('charge', forceManyBody().strength(layoutOptions.manyBodyStrength ?? -240))

  // 无探索中心时保留弱向心力，防止图谱漂移出世界坐标范围
  if (!centerId) {
    sim.force('center', forceCenter(width / 2, height / 2))
  }

  if (layoutOptions.useCollide !== false) {
    sim.force('collide', forceCollide().radius((d) => (d.size || 38) / 2 + 18).strength(0.85))
  }

  // 弱径向约束：拓扑层级（跳数）决定目标半径，柔性约束而非硬锁圆环（§6.3）
  const hopConstraint = layoutOptions.hopConstraint
  if (hopConstraint && hopConstraint.enabled !== false && centerId) {
    const baseRadius = hopConstraint.baseRadius ?? Math.min(width, height) * 0.16
    const hopSpacing = hopConstraint.hopSpacing ?? Math.min(width, height) * 0.13
    const strength = hopConstraint.strength ?? 0.055
    sim.force(
      'radial',
      forceRadial((d) => baseRadius + (hops.get(String(d.id)) ?? 1) * hopSpacing, width / 2, height / 2).strength(strength),
    )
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
