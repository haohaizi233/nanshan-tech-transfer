import {
  DEFAULT_VIEWPORT_PADDING,
  captureViewportSnapshot,
  computeFitScale,
  computeGraphBounds,
  isUsableSize,
  resolveResizeAction,
} from '../../utils/knowledge-graph/graphViewportMath'

/**
 * 图谱相机视口管理。
 *
 * 职责：
 * - 获取图谱真实可用尺寸与节点包围盒，计算合理 Fit Scale；
 * - 保持相机中心（窗口缩放 / 侧栏开合 / 全屏尺寸稳定）；
 * - 保存与恢复视口状态（全屏进入 / 退出）；
 * - 区分用户主动缩放与程序自动缩放，防止重复自动 Fit；
 * - 串行化 G6 视口操作，消除竞态。
 *
 * 仅使用本机 @antv/g6 5.1.x 已验证 API：
 * getZoom / zoomTo / translateBy / fitCenter / getCanvasByViewport / getViewportByCanvas / getCanvasCenter。
 */
export function useGraphViewport({ getGraph, getContainer, getGraphData, onCameraChange } = {}) {
  let disposed = false
  let opQueue = Promise.resolve()
  let lastFitKey = ''
  let userMovedCamera = false
  let savedSnapshot = null

  function enqueue(task) {
    if (disposed) return Promise.resolve()
    const run = opQueue.then(() => (disposed ? undefined : task()))
    opQueue = run.catch(() => {})
    return run
  }

  function containerSize() {
    const el = typeof getContainer === 'function' ? getContainer() : null
    if (!el) return null
    return { width: el.clientWidth, height: el.clientHeight }
  }

  function worldCenterOfViewport(graph) {
    const [cx, cy] = graph.getCanvasCenter()
    const [wx, wy] = graph.getCanvasByViewport([cx, cy])
    return { x: wx, y: wy }
  }

  /** 程序自动 Fit 前调用；用户拖拽 / 滚轮缩放后应调用 markUserInteraction */
  function markUserInteraction() {
    userMovedCamera = true
  }

  function clearUserInteraction() {
    userMovedCamera = false
  }

  /**
   * 完整重新 Fit：计算包围盒 → Fit Scale → zoomTo → fitCenter。
   * @param {object} opts
   * @param {string} opts.reason 触发原因（用于去重与日志）
   * @param {boolean} opts.force 无条件 Fit（用户点击「适应画布」/ 更换探索中心 / 布局完成）
   */
  function fitView({ reason = 'manual-fit', force = false, padding = DEFAULT_VIEWPORT_PADDING } = {}) {
    return enqueue(async () => {
      const graph = getGraph?.()
      if (!graph || graph.destroyed || disposed) return false
      const size = containerSize()
      if (!size || !isUsableSize(size.width, size.height)) return false

      const data = typeof getGraphData === 'function' ? getGraphData() : graph.getData?.()
      const bounds = computeGraphBounds(data?.nodes || [], { hiddenNodeIds: getHiddenNodeIds() })

      // 防止重复自动 Fit：同一拓扑 + 同一尺寸 + 非强制 + 用户未动过相机时跳过
      const fitKey = `${reason}:${Math.round(size.width)}x${Math.round(size.height)}:${bounds.counted}:${bounds.minX?.toFixed?.(1)}:${bounds.minY?.toFixed?.(1)}`
      if (!force && userMovedCamera) return false
      if (!force && fitKey === lastFitKey) return false

      const fitScale = computeFitScale(bounds, size, { padding })
      if (fitScale === null) return false

      try {
        await graph.zoomTo(fitScale)
        if (disposed || graph.destroyed) return false
        await graph.fitCenter()
        if (disposed || graph.destroyed) return false
        lastFitKey = fitKey
        userMovedCamera = false
        notifyCameraChange(graph)
        return true
      } catch {
        return false
      }
    })
  }

  function getHiddenNodeIds() {
    return getGraphData?.()?.hiddenNodeIds || new Set()
  }

  /**
   * 保持当前观察中心：容器尺寸变化（窗口缩放 / 侧栏开合）后把原世界中心拉回视口中心。
   * 不重置缩放比例，不重新计算布局。
   */
  function keepCenter(worldCenter) {
    return enqueue(async () => {
      const graph = getGraph?.()
      if (!graph || graph.destroyed || disposed || !worldCenter) return false
      const size = containerSize()
      if (!size || !isUsableSize(size.width, size.height)) return false
      try {
        const [cx, cy] = graph.getCanvasCenter()
        const [sx, sy] = graph.getViewportByCanvas([worldCenter.x, worldCenter.y])
        const dx = cx - sx
        const dy = cy - sy
        if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) return true
        await graph.translateBy([dx, dy])
        notifyCameraChange(graph)
        return true
      } catch {
        return false
      }
    })
  }

  /** 尺寸变化统一入口：按原因决定相机行为（见 graphViewportMath.resolveResizeAction） */
  function handleResize(prevSize, nextSize, reason = 'container-resize') {
    const action = resolveResizeAction(prevSize, nextSize, reason)
    if (action === 'ignore') return Promise.resolve(false)
    const graph = getGraph?.()
    if (!graph || graph.destroyed) return Promise.resolve(false)
    if (action === 'decide') {
      if (reason === 'fullscreen-exit' && savedSnapshot) {
        return restore(savedSnapshot)
      }
      return fitView({ reason, force: true })
    }
    // keepCenter：捕捉当前世界中心 → 尺寸已变更 → 拉回中心
    const center = worldCenterOfViewport(graph)
    return keepCenter(center)
  }

  /** 进入全屏前保存视口；尺寸稳定后可放大并居中（fitView force） */
  function save() {
    const graph = getGraph?.()
    if (!graph || graph.destroyed) return null
    savedSnapshot = captureViewportSnapshot({
      zoom: graph.getZoom(),
      worldCenter: worldCenterOfViewport(graph),
    })
    return savedSnapshot
  }

  function restore(snapshot = savedSnapshot) {
    return enqueue(async () => {
      const graph = getGraph?.()
      if (!graph || graph.destroyed || disposed || !snapshot) return false
      try {
        await graph.zoomTo(snapshot.zoom)
        if (disposed || graph.destroyed) return false
        if (snapshot.worldCenter) {
          await keepCenter(snapshot.worldCenter)
        } else {
          await graph.fitCenter()
        }
        notifyCameraChange(graph)
        return true
      } catch {
        return false
      }
    })
  }

  function focusNode(nodeId) {
    return enqueue(async () => {
      const graph = getGraph?.()
      if (!graph || graph.destroyed || disposed || !nodeId) return false
      try {
        await graph.focusElement(nodeId, true)
        markUserInteraction()
        notifyCameraChange(graph)
        return true
      } catch {
        return false
      }
    })
  }

  function zoomBy(ratio) {
    return enqueue(async () => {
      const graph = getGraph?.()
      if (!graph || graph.destroyed || disposed) return false
      try {
        await graph.zoomBy(ratio)
        markUserInteraction()
        notifyCameraChange(graph)
        return true
      } catch {
        return false
      }
    })
  }

  function getZoom() {
    const graph = getGraph?.()
    if (!graph || graph.destroyed) return 1
    try {
      return graph.getZoom() || 1
    } catch {
      return 1
    }
  }

  function notifyCameraChange(graph) {
    if (typeof onCameraChange !== 'function') return
    try {
      onCameraChange({ zoom: graph.getZoom() })
    } catch {
      // 相机通知失败不影响主流程
    }
  }

  function dispose() {
    disposed = true
    savedSnapshot = null
  }

  return {
    fitView,
    keepCenter,
    handleResize,
    save,
    restore,
    focusNode,
    zoomBy,
    getZoom,
    markUserInteraction,
    clearUserInteraction,
    dispose,
  }
}
