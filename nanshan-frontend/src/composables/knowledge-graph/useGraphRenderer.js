import { Graph } from '@antv/g6'
import { onBeforeUnmount, ref } from 'vue'
import { getSessionIdentity } from '../../api/client'
import { authorizationEpoch } from '../../utils/adminAccess'
import { recordGraphRender, registerGraphInstance, registerGraphRaf } from '../../utils/adminPerfMonitor'
import {
  computeInteractionStateDelta,
  createSerialRenderScheduler,
} from '../../utils/knowledge-graph/graphRenderScheduler'
import { isUsableSize, resolveLodLevel, shouldShowNodeLabel } from '../../utils/knowledge-graph/graphViewportMath'
import {
  LAYOUT_PROTOCOL_VERSION,
  LAYOUT_STATUS,
  LAYOUT_WORLD_HEIGHT,
  LAYOUT_WORLD_WIDTH,
  computeGraphSignature,
} from './graphLayoutProtocol'
import { buildPositionCacheKey, getCachedPositions, setCachedPositions } from './graphPositionCache'
import { useGraphLayoutWorker } from './useGraphLayoutWorker'
import { useGraphViewport } from './useGraphViewport'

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

export function useGraphRenderer(containerRef, callbacks = {}, extraOptions = {}) {
  const { minimapContainerRef = null } = extraOptions
  let graph = null
  let resizeObserver = null
  let lastCenterId = null
  let lastLodLevel = null
  let lodRafId = 0
  let resizeRafId = 0
  let disposed = false
  let requestedInteraction = {}
  let pendingResizeReason = 'container-resize'
  let lastSize = { width: 0, height: 0 }
  let userInteractionCleanups = []
  let hoverNodeId = null
  let lastInteractionState = {
    selectedNodeId: null,
    selectedEdgeId: null,
    highlightNodeSet: new Set(),
    highlightEdgeSet: new Set(),
    hasHighlight: false,
  }
  const currentLayout = ref('force')
  const isReady = ref(false)
  const zoomLevel = ref(1)
  const layoutWorker = useGraphLayoutWorker()

  const viewport = useGraphViewport({
    getGraph: () => graph,
    getContainer: () => containerRef.value,
    getGraphData: () => graph?.getData?.() || { nodes: [], edges: [] },
    onCameraChange: ({ zoom }) => {
      zoomLevel.value = zoom
    },
  })

  function applyZoomLod({ force = false } = {}) {
    const g = graph
    if (!g || !isReady.value || g.destroyed || disposed) return
    try {
      const data = g.getData?.() || {}
      const nodes = data.nodes || []
      const edges = data.edges || []
      const zoom = typeof g.getZoom === 'function' ? Number(g.getZoom() || 1) : 1
      zoomLevel.value = zoom
      const level = resolveLodLevel({ zoom, nodeCount: nodes.length, prevLevel: lastLodLevel ?? 1 })
      if (!force && level === lastLodLevel) return
      lastLodLevel = level
      const highlightNodeSet = lastInteractionState.highlightNodeSet
      const highlightEdgeSet = lastInteractionState.highlightEdgeSet
      const nextNodes = nodes.map((n) => ({
        id: n.id,
        style: {
          labelOpacity: shouldShowNodeLabel(n, {
            lodLevel: level,
            hoverNodeId,
            selectedNodeId: lastInteractionState.selectedNodeId,
            highlightNodeIds: highlightNodeSet,
          })
            ? 1
            : 0,
        },
      }))
      const nextEdges = edges.map((e) => {
        // LOD 0 隐藏普通边标签；LOD 1 仅显示选中关系与路径 / 证据关系；LOD 2 显示更多关系名
        const isKeyEdge = highlightEdgeSet.has(e.id) || lastInteractionState.selectedEdgeId === e.id
        const show = isKeyEdge || level >= 2
        return { id: e.id, style: { labelOpacity: show ? 0.92 : 0 } }
      })
      if (nextNodes.length || nextEdges.length) {
        g.updateData?.({ nodes: nextNodes, edges: nextEdges })
        void g.draw?.()
      }
    } catch {
      // LOD 仅属视觉优化，销毁竞态下静默跳过
    }
  }

  /** 仅刷新指定节点 / 边的标签可见性（hover / 选中变化时局部更新，不全量重建） */
  function updateLabelVisibilityFor(nodeIds = [], edgeIds = []) {
    const g = graph
    if (!g || !isReady.value || g.destroyed || disposed) return
    try {
      const data = g.getData?.() || {}
      const level = lastLodLevel ?? 1
      const nextNodes = []
      for (const id of nodeIds) {
        if (!id) continue
        const n = (data.nodes || []).find((item) => item.id === id)
        if (!n) continue
        nextNodes.push({
          id,
          style: {
            labelOpacity: shouldShowNodeLabel(n, {
              lodLevel: level,
              hoverNodeId,
              selectedNodeId: lastInteractionState.selectedNodeId,
              highlightNodeIds: lastInteractionState.highlightNodeSet,
            })
              ? 1
              : 0,
          },
        })
      }
      const nextEdges = []
      for (const id of edgeIds) {
        if (!id) continue
        const isKeyEdge = lastInteractionState.highlightEdgeSet.has(id) || lastInteractionState.selectedEdgeId === id
        nextEdges.push({ id, style: { labelOpacity: isKeyEdge || level >= 2 ? 0.92 : 0 } })
      }
      if (nextNodes.length || nextEdges.length) {
        g.updateData?.({ nodes: nextNodes, edges: nextEdges })
        void g.draw?.()
      }
    } catch {
      // 局部标签更新失败不影响主流程
    }
  }

  function bindUserInteractionTracking(el) {
    const onWheel = () => viewport.markUserInteraction()
    let pointerActive = false
    let pointerMoved = false
    let startX = 0
    let startY = 0
    const onPointerDown = (evt) => {
      pointerActive = true
      pointerMoved = false
      startX = evt.clientX
      startY = evt.clientY
    }
    const onPointerMove = (evt) => {
      if (!pointerActive) return
      if (Math.abs(evt.clientX - startX) > 3 || Math.abs(evt.clientY - startY) > 3) {
        pointerMoved = true
      }
    }
    const onPointerUp = () => {
      if (pointerActive && pointerMoved) viewport.markUserInteraction()
      pointerActive = false
    }
    el.addEventListener('wheel', onWheel, { passive: true })
    el.addEventListener('pointerdown', onPointerDown, { passive: true })
    el.addEventListener('pointermove', onPointerMove, { passive: true })
    el.addEventListener('pointerup', onPointerUp, { passive: true })
    userInteractionCleanups.push(() => {
      el.removeEventListener('wheel', onWheel)
      el.removeEventListener('pointerdown', onPointerDown)
      el.removeEventListener('pointermove', onPointerMove)
      el.removeEventListener('pointerup', onPointerUp)
    })
  }

  function ensureGraph() {
    if (disposed) return null
    const el = containerRef.value
    if (!el) return null
    if (graph) return graph

    const width = Math.max(320, el.clientWidth || 800)
    const height = Math.max(420, el.clientHeight || 620)
    lastSize = { width: el.clientWidth || width, height: el.clientHeight || height }

    const minimapContainer = minimapContainerRef?.value || null
    const minimapOptions = {
      type: 'minimap',
      key: 'kg-minimap',
      size: minimapContainer ? [156, 100] : [150, 96],
      position: 'bottom-right',
    }
    // 外置 minimap 容器由工作台布局定位（真实画布右下角），
    // 避免 G6 内置容器在创建时一次性计算 left/top 导致 resize 后漂移。
    if (minimapContainer) minimapOptions.container = minimapContainer

    graph = new Graph({
      container: el,
      width,
      height,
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
      plugins: [minimapOptions],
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
    graph.on('node:pointerenter', (evt) => {
      const id = evt?.target?.id
      if (!id) return
      const prev = hoverNodeId
      hoverNodeId = id
      if (prev !== id) updateLabelVisibilityFor([prev, id])
      if (callbacks.onNodeHover) callbacks.onNodeHover(id, evt)
    })
    graph.on('node:pointerleave', () => {
      const prev = hoverNodeId
      hoverNodeId = null
      if (prev) updateLabelVisibilityFor([prev])
      if (callbacks.onNodeHoverEnd) callbacks.onNodeHoverEnd()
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

    bindUserInteractionTracking(el)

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
          // 拒绝零宽高或隐藏容器
          if (!isUsableSize(w, h)) return
          // 同帧多次通知合并后比较与上次实际尺寸，未变化则忽略
          if (w === lastSize.width && h === lastSize.height) return
          const prevSize = lastSize
          lastSize = { width: w, height: h }
          const reason = pendingResizeReason
          pendingResizeReason = 'container-resize'
          try {
            graph.resize(w, h)
          } catch {
            return
          }
          syncMinimapSize()
          // 尺寸稳定后按原因决定相机行为（保持中心 / 重新 Fit）
          void viewport.handleResize(prevSize, lastSize, reason).then(() => {
            if (!disposed && isReady.value) applyZoomLod({ force: true })
          })
        })
      })
      resizeObserver.observe(el)
    }

    return graph
  }

  /** 全屏 / 普通模式切换后按模式更新小地图尺寸（不销毁重建 Graph 实例） */
  function syncMinimapSize() {
    if (!graph || graph.destroyed) return
    try {
      const minimap = graph.getPluginInstance?.('kg-minimap')
      if (!minimap || typeof minimap.update !== 'function') return
      const isFull = typeof document !== 'undefined' && Boolean(document.fullscreenElement)
      minimap.update({ size: isFull ? [180, 116] : [156, 100] })
    } catch {
      // 小地图不可用时不阻塞主图谱
    }
  }

  /**
   * 供外部（工作台）通知下一次尺寸变化的原因：
   * 'fullscreen-enter' | 'fullscreen-exit' | 'panel-collapse' | 'panel-expand' | 'manual-fit' | 'container-resize'
   */
  function noteResizeReason(reason) {
    if (reason) pendingResizeReason = reason
    if (reason === 'fullscreen-enter' || reason === 'fullscreen-exit') {
      if (reason === 'fullscreen-enter') viewport.save()
    }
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
        lastLodLevel = null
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
            const tierWorkerOpts = {
              S: { alphaDecay: 0.1, alphaMin: 0.025, velocityDecay: 0.45, manyBodyStrength: -300, useCollide: true, maxIterations: 140, hopConstraint: { enabled: true, strength: 0.055 } },
              M: { alphaDecay: 0.18, alphaMin: 0.05, velocityDecay: 0.55, manyBodyStrength: -220, useCollide: true, maxIterations: 100, hopConstraint: { enabled: true, strength: 0.04 } },
              L: { alphaDecay: 0.32, alphaMin: 0.12, velocityDecay: 0.65, manyBodyStrength: -160, useCollide: false, maxIterations: 65, hopConstraint: { enabled: false } },
            }[tier]
            // 增量展开稳定：已有节点优先复用当前坐标；新节点在已定位邻居附近确定性撒点（§6.5）
            const positionedIds = new Set(initialPositions.keys())
            const seeded = new Set()
            for (const e of edges) {
              const s = String(e?.source ?? '')
              const t = String(e?.target ?? '')
              for (const [a, b] of [[s, t], [t, s]]) {
                if (!a || !b) continue
                const hasA = positionedIds.has(a) || nodes.some((n) => String(n.id) === a && Number.isFinite(n?.style?.x))
                const nodeB = nodes.find((n) => String(n.id) === b)
                const bHasOwn = Number.isFinite(nodeB?.style?.x) && Number.isFinite(nodeB?.style?.y)
                if (!hasA || bHasOwn || seeded.has(b)) continue
                const anchor = initialPositions.get(a)
                if (!anchor) continue
                let hash = 0
                for (let i = 0; i < b.length; i += 1) hash = (hash * 31 + b.charCodeAt(i)) >>> 0
                const angle = (hash % 360) * (Math.PI / 180)
                initialPositions.set(b, {
                  x: anchor.x + Math.cos(angle) * 46,
                  y: anchor.y + Math.sin(angle) * 46,
                })
                seeded.add(b)
              }
            }
            // 世界坐标布局：与视口尺寸解耦，缓存位置不因窗口变化失效（§6.2）
            const layoutRes = await layoutWorker.computeLayout({
              nodes,
              edges,
              centerId: task.centerId,
              layoutType: 'force',
              layoutOptions: tierWorkerOpts,
              initialPositions,
              maxIterations: tierWorkerOpts.maxIterations,
              deadlineMs: 2500,
              width: LAYOUT_WORLD_WIDTH,
              height: LAYOUT_WORLD_HEIGHT,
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
        // 数据首次渲染完成后由视口管理器统一 Fit（禁止 G6 autoFit 与手动 Fit 无序并行）
        await viewport.fitView({ reason: 'data-loaded', force: true })
        if (disposed || g.destroyed || graph !== g || isStale()) return
        applyZoomLod({ force: tier !== 'S' })
        syncMinimapSize()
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
        isReady.value = true
        // 布局算法切换完成后重新适配（事件表：切换布局算法 → 布局完成后重新适配）
        await viewport.fitView({ reason: 'layout-changed', force: true })
        if (disposed || g.destroyed || graph !== g || isStale()) return
        applyZoomLod({ force: true })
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
      // 选中 / 高亮变化影响标签优先级：仅更新变化元素的标签
      const changedNodeIds = []
      const changedEdgeIds = []
      for (const id of Object.keys(updates)) {
        if (allEdgeIds.includes(id)) changedEdgeIds.push(id)
        else changedNodeIds.push(id)
      }
      updateLabelVisibilityFor(
        [selectedNodeId, lastCenterId, ...changedNodeIds].filter(Boolean),
        [selectedEdgeId, ...changedEdgeIds].filter(Boolean),
      )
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
    void viewport.zoomBy(1.2)
  }

  function zoomOut() {
    void viewport.zoomBy(0.83)
  }

  function fitView() {
    viewport.clearUserInteraction()
    return viewport.fitView({ reason: 'manual-fit', force: true })
  }

  function focusNode(nodeId) {
    return viewport.focusNode(nodeId)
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
    for (const cleanup of userInteractionCleanups) {
      try {
        cleanup()
      } catch {
        // ignore
      }
    }
    userInteractionCleanups = []
    scheduler.dispose()
    layoutWorker.dispose()
    viewport.dispose()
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
    lastLodLevel = null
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
    zoomLevel,
    setData,
    applyInteractionState,
    switchLayout,
    zoomIn,
    zoomOut,
    fitView,
    focusNode,
    noteResizeReason,
    syncMinimapSize,
    destroy,
  }
}
