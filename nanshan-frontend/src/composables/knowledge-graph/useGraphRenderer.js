import { Graph } from '@antv/g6'
import { onBeforeUnmount, ref } from 'vue'
import { getSessionIdentity } from '../../api/client'
import { authorizationEpoch } from '../../utils/adminAccess'
import { recordGraphRender, registerGraphInstance, registerGraphRaf } from '../../utils/adminPerfMonitor'
import {
  computeInteractionStateDelta,
  createSerialRenderScheduler,
} from '../../utils/knowledge-graph/graphRenderScheduler'
import { LAYOUT_PROTOCOL_VERSION, LAYOUT_STATUS, computeGraphSignature } from './graphLayoutProtocol'
import { buildPositionCacheKey, getCachedPositions, setCachedPositions } from './graphPositionCache'
import { useGraphLayoutWorker } from './useGraphLayoutWorker'

export { computeInteractionStateDelta, createSerialRenderScheduler }

function resolveGraphTier(nodeCount = 0, edgeCount = 0) {
  if (nodeCount > 500 || edgeCount > 1500) return 'L'
  if (nodeCount > 150 || edgeCount > 400) return 'M'
  return 'S'
}

function buildLayoutConfig(layoutType, centerId, { tier = 'S', largeGraph = false } = {}) {
  const effectiveTier = largeGraph && tier === 'S' ? 'M' : tier
  if (layoutType === 'radial') {
    return {
      type: 'radial',
      focusNode: centerId || undefined,
      unitRadius: 110,
      linkDistance: 120,
      preventOverlap: effectiveTier !== 'L',
      nodeSize: 56,
    }
  }
  if (layoutType === 'dagre') {
    return {
      type: 'dagre',
      rankdir: 'LR',
      nodesep: 38,
      ranksep: 88,
    }
  }
  const tierParams = {
    S: { alphaDecay: 0.1, alphaMin: 0.025, velocityDecay: 0.45, preventOverlap: true, strength: -300, useCollide: true },
    M: { alphaDecay: 0.18, alphaMin: 0.05, velocityDecay: 0.55, preventOverlap: false, strength: -220, useCollide: true },
    L: { alphaDecay: 0.32, alphaMin: 0.12, velocityDecay: 0.65, preventOverlap: false, strength: -160, useCollide: false },
  }[effectiveTier] || { alphaDecay: 0.1, alphaMin: 0.025, velocityDecay: 0.45, preventOverlap: true, strength: -300, useCollide: true }

  const cfg = {
    type: 'd3-force',
    preventOverlap: tierParams.preventOverlap,
    nodeSize: (d) => (d?.style?.size || 38) + 18,
    link: {
      distance: 135,
      strength: 0.7,
    },
    manyBody: {
      strength: tierParams.strength,
    },
    alphaDecay: tierParams.alphaDecay,
    alphaMin: tierParams.alphaMin,
    velocityDecay: tierParams.velocityDecay,
  }
  if (tierParams.useCollide) {
    cfg.collide = {
      radius: (d) => ((d?.style?.size || 38) / 2) + 18,
      strength: 0.85,
    }
  }
  return cfg
}

export function useGraphRenderer(containerRef, callbacks = {}) {
  let graph = null
  let resizeObserver = null
  let lastCenterId = null
  let lastLodCompact = null
  let lodRafId = 0
  let resizeRafId = 0
  let disposed = false
  let requestedInteraction = {}
  let lastInteractionState = {
    selectedNodeId: null,
    selectedEdgeId: null,
    highlightNodeSet: new Set(),
    highlightEdgeSet: new Set(),
    hasHighlight: false,
  }
  const currentLayout = ref('force')
  const isReady = ref(false)
  const layoutWorker = useGraphLayoutWorker()

  async function applyZoomLod({ force = false } = {}) {
    const g = graph
    if (!g || !isReady.value || g.destroyed || disposed) return
    try {
      const data = g.getData?.() || {}
      const nodes = data.nodes || []
      const edges = data.edges || []
      const zoom = typeof g.getZoom === 'function' ? Number(g.getZoom() || 1) : 1
      const compact = (zoom < 0.65 && nodes.length > 30) || nodes.length > 220
      if (!force && compact === lastLodCompact) return
      lastLodCompact = compact
      const nextNodes = nodes.map((n) => ({
        id: n.id,
        style: {
          labelOpacity: compact && n.id !== lastCenterId ? 0 : 1,
        },
      }))
      const nextEdges = edges.map((e) => ({
        id: e.id,
        style: {
          labelOpacity: compact ? 0 : 0.92,
        },
      }))
      if (nextNodes.length || nextEdges.length) {
        g.updateData?.({ nodes: nextNodes, edges: nextEdges })
        await g.draw?.()
      }
    } catch {
      // LOD 仅属视觉优化，销毁竞态下静默跳过
    }
  }

  function ensureGraph() {
    if (disposed) return null
    const el = containerRef.value
    if (!el) return null
    if (graph) return graph

    const width = Math.max(320, el.clientWidth || 800)
    const height = Math.max(420, el.clientHeight || 620)

    graph = new Graph({
      container: el,
      width,
      height,
      autoFit: 'view',
      padding: [28, 28, 28, 28],
      animation: true,
      data: { nodes: [], edges: [] },
      node: {
        type: 'circle',
        style: {
          cursor: 'pointer',
        },
        state: {
          selected: {
            stroke: '#0645E6',
            lineWidth: 4,
            shadowColor: 'rgba(22, 119, 255, 0.35)',
            shadowBlur: 18,
            opacity: 1,
          },
          active: {
            stroke: '#0645E6',
            lineWidth: 3,
            opacity: 1,
          },
          inactive: {
            opacity: 0.35,
          },
        },
      },
      edge: {
        type: 'quadratic',
        style: {
          cursor: 'pointer',
          endArrow: true,
        },
        state: {
          selected: {
            stroke: '#0868F5',
            lineWidth: 3,
            labelFill: '#0645E6',
            opacity: 1,
          },
          active: {
            stroke: '#0868F5',
            lineWidth: 3,
            labelFill: '#0645E6',
            opacity: 1,
          },
          inactive: {
            opacity: 0.25,
          },
        },
      },
      layout: buildLayoutConfig(currentLayout.value),
      behaviors: [
        'drag-canvas',
        'zoom-canvas',
        'drag-element',
        {
          type: 'hover-activate',
          degree: 1,
          state: 'active',
          inactiveState: 'inactive',
        },
      ],
      plugins: [
        {
          type: 'minimap',
          key: 'kg-minimap',
          size: [150, 96],
          position: 'bottom-right',
        },
      ],
    })

    registerGraphInstance(1)

    graph.on('node:click', (evt) => {
      const id = evt?.target?.id
      if (id && callbacks.onNodeClick) callbacks.onNodeClick(id, evt)
    })
    graph.on('node:dblclick', (evt) => {
      const id = evt?.target?.id
      if (id && callbacks.onNodeDblClick) callbacks.onNodeDblClick(id, evt)
    })
    graph.on('node:contextmenu', (evt) => {
      evt?.preventDefault?.()
      const id = evt?.target?.id
      if (id && callbacks.onNodeContextMenu) callbacks.onNodeContextMenu(id, evt)
    })
    graph.on('edge:click', (evt) => {
      const id = evt?.target?.id
      if (id && callbacks.onEdgeClick) callbacks.onEdgeClick(id, evt)
    })
    graph.on('canvas:click', () => {
      if (callbacks.onCanvasClick) callbacks.onCanvasClick()
    })
    graph.on('aftertransform', () => {
      if (disposed || !isReady.value || (typeof document !== 'undefined' && document.hidden)) return
      if (lodRafId) return
      registerGraphRaf(1)
      lodRafId = requestAnimationFrame(() => {
        lodRafId = 0
        registerGraphRaf(-1)
        if (!disposed && isReady.value && (typeof document === 'undefined' || !document.hidden)) {
          applyZoomLod()
        }
      })
    })

    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(() => {
        if (!graph || !containerRef.value || disposed || (typeof document !== 'undefined' && document.hidden)) return
        if (resizeRafId) return
        registerGraphRaf(1)
        resizeRafId = requestAnimationFrame(() => {
          resizeRafId = 0
          registerGraphRaf(-1)
          if (!graph || !containerRef.value || disposed || graph.destroyed) return
          const w = containerRef.value.clientWidth
          const h = containerRef.value.clientHeight
          if (w > 100 && h > 100) {
            graph.setSize(w, h)
          }
        })
      })
      resizeObserver.observe(el)
    }

    return graph
  }

  const scheduler = createSerialRenderScheduler(async (task, isStale) => {
    const g = ensureGraph()
    if (!g || disposed || g.destroyed || isStale()) return
    isReady.value = false
    try {
      if (task.kind === 'data') {
        const tStart = performance.now()
        const nodes = task.data?.nodes || []
        const edges = task.data?.edges || []
        const tier = resolveGraphTier(nodes.length, edges.length)
        lastCenterId = task.centerId
        lastLodCompact = null
        lastInteractionState = {
          selectedNodeId: null,
          selectedEdgeId: null,
          highlightNodeSet: new Set(),
          highlightEdgeSet: new Set(),
          hasHighlight: false,
        }

        let renderData = task.data || { nodes: [], edges: [] }
        let workerElapsedMs = 0
        let fromCache = false
        let usedWorker = false
        let tLayoutReady = tStart

        if (currentLayout.value === 'force' && nodes.length > 0 && task.relayout !== false) {
          const graphSig = computeGraphSignature(nodes, edges, task.centerId, 'force')
          const cacheKey = buildPositionCacheKey({
            sessionIdentity: getSessionIdentity(),
            authzEpoch: authorizationEpoch.value,
            layoutVersion: LAYOUT_PROTOCOL_VERSION,
            layoutType: 'force',
            centerId: task.centerId,
            graphSignature: graphSig,
          })
          let posMap = getCachedPositions(cacheKey)
          if (posMap) {
            fromCache = true
          } else {
            const existingNodes = g.getData?.()?.nodes || []
            const initialPositions = new Map()
            for (const en of existingNodes) {
              const x = en?.style?.x
              const y = en?.style?.y
              if (Number.isFinite(x) && Number.isFinite(y)) {
                initialPositions.set(String(en.id), { x, y })
              }
            }
            const el = containerRef.value
            const w = Math.max(320, el?.clientWidth || 800)
            const h = Math.max(420, el?.clientHeight || 620)
            const tierWorkerOpts = {
              S: { alphaDecay: 0.1, alphaMin: 0.025, velocityDecay: 0.45, manyBodyStrength: -300, useCollide: true, maxIterations: 140 },
              M: { alphaDecay: 0.18, alphaMin: 0.05, velocityDecay: 0.55, manyBodyStrength: -220, useCollide: true, maxIterations: 100 },
              L: { alphaDecay: 0.32, alphaMin: 0.12, velocityDecay: 0.65, manyBodyStrength: -160, useCollide: false, maxIterations: 65 },
            }[tier]
            const layoutRes = await layoutWorker.computeLayout({
              nodes,
              edges,
              centerId: task.centerId,
              layoutType: 'force',
              layoutOptions: tierWorkerOpts,
              initialPositions,
              maxIterations: tierWorkerOpts.maxIterations,
              deadlineMs: 2500,
              width: w,
              height: h,
            })
            if (disposed || g.destroyed || graph !== g || isStale() || layoutRes.status === LAYOUT_STATUS.CANCELLED) {
              return
            }
            workerElapsedMs = layoutRes.elapsedMs || 0
            usedWorker = Boolean(layoutRes.usedWorker)
            if (layoutRes.positions) {
              posMap = layoutRes.positions
              setCachedPositions(cacheKey, posMap)
            }
          }
          tLayoutReady = performance.now()
          if (posMap) {
            renderData = {
              nodes: nodes.map((n) => {
                const pos = posMap.get(String(n.id))
                if (!pos) return n
                return { ...n, style: { ...(n.style || {}), x: pos.x, y: pos.y } }
              }),
              edges,
            }
          }
          g.setOptions?.({ animation: false, layout: undefined })
          g.setData(renderData)
        } else {
          g.setOptions?.({ animation: false })
          g.setData(renderData)
          if (task.relayout) {
            g.setLayout(buildLayoutConfig(currentLayout.value, task.centerId, { tier }))
          }
          tLayoutReady = performance.now()
        }

        const tAfterData = performance.now()
        await g.render()
        if (disposed || g.destroyed || graph !== g || isStale()) return
        const tAfterRender = performance.now()
        recordGraphRender()
        isReady.value = true
        await applyZoomLod({ force: tier !== 'S' })
        const tEnd = performance.now()
        if (typeof window !== 'undefined' && window.__NANSHAN_PERF__) {
          window.__NANSHAN_KG_LAST_STAGE__ = {
            tier,
            nodeCount: nodes.length,
            edgeCount: edges.length,
            fromCache,
            usedWorker,
            workerElapsedMs,
            layoutReadyMs: Number((tLayoutReady - tStart).toFixed(2)),
            setDataMs: Number((tAfterData - tLayoutReady).toFixed(2)),
            renderAndDrawMs: Number((tAfterRender - tAfterData).toFixed(2)),
            lodMs: Number((tEnd - tAfterRender).toFixed(2)),
            totalMs: Number((tEnd - tStart).toFixed(2)),
          }
        }
      } else if (task.kind === 'layout') {
        const data = g.getData?.() || {}
        const tier = resolveGraphTier(data.nodes?.length || 0, data.edges?.length || 0)
        g.setOptions?.({ animation: false })
        g.setLayout(buildLayoutConfig(task.layoutType, task.centerId, { tier }))
        await g.layout()
        if (disposed || g.destroyed || graph !== g || isStale()) return
        await g.fitView()
        if (disposed || g.destroyed || graph !== g || isStale()) return
        isReady.value = true
        await applyZoomLod()
      }
      if (!isStale()) await applyInteractionState(requestedInteraction)
    } catch (err) {
      if (!disposed && !g.destroyed && callbacks.onRenderError) {
        callbacks.onRenderError(err)
      }
    }
  })

  function setData(data, { centerId = null, relayout = true } = {}) {
    if (disposed) return Promise.resolve()
    return scheduler.schedule({
      kind: 'data',
      data,
      centerId,
      relayout,
    })
  }

  async function applyInteractionState(state = {}) {
    requestedInteraction = state
    const g = graph
    if (!g || !isReady.value || g.destroyed || disposed) return
    const { selectedNodeId = null, selectedEdgeId = null, highlightNodeIds = [], highlightEdgeIds = [] } = state
    try {
      const data = g.getData?.() || {}
      const allNodeIds = (data.nodes || []).map((n) => n.id)
      const allEdgeIds = (data.edges || []).map((e) => e.id)
      const { updates, changedCount, nextState } = computeInteractionStateDelta(
        lastInteractionState,
        { selectedNodeId, selectedEdgeId, highlightNodeIds, highlightEdgeIds },
        { allNodeIds, allEdgeIds, focusNodeId: lastCenterId },
      )
      lastInteractionState = nextState
      if (changedCount === 0) return
      await g.setElementState?.(updates, false)
    } catch {
      // 交互态增量更新失败时不影响画布主流程
    }
  }

  function switchLayout(layoutType, centerId = null) {
    currentLayout.value = layoutType
    if (!graph || disposed) return Promise.resolve()
    return scheduler.schedule({
      kind: 'layout',
      layoutType,
      centerId,
    })
  }

  function zoomIn() {
    graph?.zoomBy?.(1.2)
  }

  function zoomOut() {
    graph?.zoomBy?.(0.83)
  }

  function fitView() {
    graph?.fitView?.()
  }

  function focusNode(nodeId) {
    if (!graph || !nodeId) return
    graph.focusElement?.(nodeId, true)
  }

  function destroy() {
    disposed = true
    if (lodRafId) {
      cancelAnimationFrame(lodRafId)
      lodRafId = 0
      registerGraphRaf(-1)
    }
    if (resizeRafId) {
      cancelAnimationFrame(resizeRafId)
      resizeRafId = 0
      registerGraphRaf(-1)
    }
    scheduler.dispose()
    layoutWorker.dispose()
    if (resizeObserver) {
      resizeObserver.disconnect()
      resizeObserver = null
    }
    lastInteractionState = {
      selectedNodeId: null,
      selectedEdgeId: null,
      highlightNodeSet: new Set(),
      highlightEdgeSet: new Set(),
      hasHighlight: false,
    }
    lastCenterId = null
    lastLodCompact = null
    if (graph) {
      try {
        graph.stopLayout?.()
        const minimap = graph.getPluginInstance?.('kg-minimap')
        if (minimap) {
          minimap.onTransform?.cancel?.()
          minimap.renderMinimap = () => {}
          minimap.renderMask = () => {}
        }
        graph.setBehaviors?.([])
        graph.setPlugins?.([])
        graph.off?.()
      } catch {
        // ignore listener/plugin cleanup errors on destroyed instance
      }
      graph.destroy()
      graph = null
      registerGraphInstance(-1)
    }
    const el = containerRef.value
    if (el) {
      el.querySelectorAll('canvas').forEach((c) => {
        c.width = 0
        c.height = 0
      })
      el.replaceChildren()
    }
    isReady.value = false
  }

  onBeforeUnmount(() => {
    destroy()
  })

  return {
    currentLayout,
    isReady,
    setData,
    applyInteractionState,
    switchLayout,
    zoomIn,
    zoomOut,
    fitView,
    focusNode,
    destroy,
  }
}
