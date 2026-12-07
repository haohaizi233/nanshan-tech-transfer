import { Graph } from '@antv/g6'
import { onBeforeUnmount, ref } from 'vue'
import { recordGraphRender } from '../../utils/adminPerfMonitor'

function buildLayoutConfig(layoutType, centerId) {
  if (layoutType === 'radial') {
    return {
      type: 'radial',
      focusNode: centerId || undefined,
      unitRadius: 110,
      linkDistance: 120,
      preventOverlap: true,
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
  return {
    type: 'd3-force',
    preventOverlap: true,
    nodeSize: (d) => (d?.style?.size || 38) + 18,
    link: {
      distance: 135,
      strength: 0.7,
    },
    manyBody: {
      strength: -340,
    },
    collide: {
      radius: (d) => ((d?.style?.size || 38) / 2) + 18,
      strength: 0.85,
    },
    alphaDecay: 0.04,
  }
}

export function useGraphRenderer(containerRef, callbacks = {}) {
  let graph = null
  let resizeObserver = null
  let lastCenterId = null
  let lastLodCompact = null
  let renderGeneration = 0
  const currentLayout = ref('force')
  const isReady = ref(false)

  function applyZoomLod() {
    // aftertransform 可能在 graph.destroy() 期间触发：G6 内部 canvas 已拆除，
    // 此时调用 getZoom/updateData 会抛错。LOD 仅属视觉优化，失败必须静默返回，
    // 避免产生 unhandledrejection 打断页面运行。
    if (!graph || !isReady.value || graph.destroyed) return
    try {
      const data = graph.getData?.() || {}
      const nodes = data.nodes || []
      const edges = data.edges || []
      const zoom = typeof graph.getZoom === 'function' ? Number(graph.getZoom() || 1) : 1
      const compact = zoom < 0.65 && nodes.length > 30
      if (compact === lastLodCompact) return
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
        graph.updateData?.({ nodes: nextNodes, edges: nextEdges })
        graph.draw?.()
      }
    } catch {
      // 忽略销毁竞态或 G6 内部状态异常，LOD 不影响图谱主流程。
    }
  }

  function ensureGraph() {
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
      },
      edge: {
        type: 'quadratic',
        style: {
          cursor: 'pointer',
          endArrow: true,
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
      applyZoomLod()
    })

    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(() => {
        if (!graph || !containerRef.value) return
        const w = containerRef.value.clientWidth
        const h = containerRef.value.clientHeight
        if (w > 100 && h > 100) {
          graph.setSize(w, h)
        }
      })
      resizeObserver.observe(el)
    }

    isReady.value = true
    return graph
  }

  async function setData(data, { centerId = null, relayout = true } = {}) {
    const g = ensureGraph()
    if (!g) return
    const gen = ++renderGeneration
    lastCenterId = centerId
    lastLodCompact = null
    try {
      g.setData(data || { nodes: [], edges: [] })
      if (relayout) {
        g.setLayout(buildLayoutConfig(currentLayout.value, centerId))
      }
      await g.render()
      if (gen !== renderGeneration || !isReady.value || graph !== g || g.destroyed) return
      recordGraphRender()
      applyZoomLod()
    } catch {
      // 组件卸载或布局重排期间 G6 实例可能已销毁，忽略此类竞态异常。
    }
  }

  function applyInteractionState({ selectedNodeId, selectedEdgeId, highlightNodeIds = [], highlightEdgeIds = [] } = {}) {
    if (!graph || !isReady.value || graph.destroyed) return
    try {
      const data = graph.getData?.() || {}
      const hlNodeSet = new Set(highlightNodeIds)
      const hlEdgeSet = new Set(highlightEdgeIds)
      const stateUpdates = {}
      for (const n of data.nodes || []) {
        const states = []
        if (n.id === selectedNodeId) states.push('selected')
        if (hlNodeSet.has(n.id)) states.push('active')
        stateUpdates[n.id] = states
      }
      for (const e of data.edges || []) {
        const states = []
        if (e.id === selectedEdgeId) states.push('selected')
        if (hlEdgeSet.has(e.id)) states.push('active')
        stateUpdates[e.id] = states
      }
      if (typeof graph.setElementState === 'function') {
        graph.setElementState(stateUpdates, false)
      }
      graph.draw?.()
    } catch {
      // 交互态增量更新失败时不影响画布主流程
    }
  }

  async function switchLayout(layoutType, centerId = null) {
    currentLayout.value = layoutType
    if (!graph) return
    const g = graph
    const gen = ++renderGeneration
    try {
      g.setLayout(buildLayoutConfig(layoutType, centerId))
      await g.layout()
      if (gen !== renderGeneration || !isReady.value || graph !== g || g.destroyed) return
      await g.fitView()
    } catch {
      // 同上：销毁竞态下忽略 G6 异常。
    }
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
    renderGeneration += 1
    if (resizeObserver) {
      resizeObserver.disconnect()
      resizeObserver = null
    }
    if (graph) {
      graph.destroy()
      graph = null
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
