function sameStateList(a, b) {
  if (a.length !== b.length) return false
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false
  }
  return true
}

function computeNodeStates(id, state, focusNodeId) {
  const states = []
  if (state.selectedNodeId === id) states.push('selected')
  if (state.highlightNodeSet.has(id)) states.push('active')
  else if (state.hasHighlight && id !== focusNodeId) states.push('inactive')
  return states
}

function computeEdgeStates(id, state) {
  const states = []
  if (state.selectedEdgeId === id) states.push('selected')
  if (state.highlightEdgeSet.has(id)) states.push('active')
  else if (state.hasHighlight) states.push('inactive')
  return states
}

/**
 * 差量计算交互状态变更：
 * - 单节点/单边点击在无路径高亮时仅更新 O(1) 个元素
 * - 路径高亮开启/关闭时仅更新状态实际发生变化的节点与边
 */
export function computeInteractionStateDelta(
  prevState,
  nextState,
  { allNodeIds = [], allEdgeIds = [], focusNodeId = null } = {},
) {
  const updates = {}
  let changedCount = 0

  const prev = prevState || {
    selectedNodeId: null,
    selectedEdgeId: null,
    highlightNodeSet: new Set(),
    highlightEdgeSet: new Set(),
    hasHighlight: false,
  }

  const nextHighlightNodeSet = new Set(nextState?.highlightNodeIds || [])
  const nextHighlightEdgeSet = new Set(nextState?.highlightEdgeIds || [])
  const next = {
    selectedNodeId: nextState?.selectedNodeId ?? null,
    selectedEdgeId: nextState?.selectedEdgeId ?? null,
    highlightNodeSet: nextHighlightNodeSet,
    highlightEdgeSet: nextHighlightEdgeSet,
    hasHighlight: nextHighlightNodeSet.size > 0 || nextHighlightEdgeSet.size > 0,
  }

  const candidateNodes = new Set()
  if (prev.hasHighlight || next.hasHighlight) {
    for (const id of allNodeIds) candidateNodes.add(id)
  } else {
    if (prev.selectedNodeId) candidateNodes.add(prev.selectedNodeId)
    if (next.selectedNodeId) candidateNodes.add(next.selectedNodeId)
  }

  for (const id of candidateNodes) {
    const prevList = computeNodeStates(id, prev, focusNodeId)
    const nextList = computeNodeStates(id, next, focusNodeId)
    if (!sameStateList(prevList, nextList)) {
      updates[id] = nextList
      changedCount += 1
    }
  }

  const candidateEdges = new Set()
  if (prev.hasHighlight || next.hasHighlight) {
    for (const id of allEdgeIds) candidateEdges.add(id)
  } else {
    if (prev.selectedEdgeId) candidateEdges.add(prev.selectedEdgeId)
    if (next.selectedEdgeId) candidateEdges.add(next.selectedEdgeId)
  }

  for (const id of candidateEdges) {
    const prevList = computeEdgeStates(id, prev)
    const nextList = computeEdgeStates(id, next)
    if (!sameStateList(prevList, nextList)) {
      updates[id] = nextList
      changedCount += 1
    }
  }

  return { updates, changedCount, nextState: next }
}

/**
 * 串行 Render Scheduler：同一 Graph 实例同一时刻最多执行一个渲染/布局事务，
 * 新拓扑请求自动合并至最新版本，避免并发 render() 竞态。
 */
export function createSerialRenderScheduler(executor) {
  let inProgress = false
  let pendingTask = null
  let disposed = false
  let generation = 0
  let waiters = []

  async function flush() {
    if (inProgress || disposed) return
    inProgress = true
    try {
      while (pendingTask && !disposed) {
        const task = pendingTask
        const taskGen = generation
        pendingTask = null
        await executor(task, () => disposed || taskGen !== generation)
      }
    } finally {
      inProgress = false
      const currentWaiters = waiters
      waiters = []
      for (const resolve of currentWaiters) resolve()
    }
  }

  function schedule(task) {
    if (disposed) return Promise.resolve()
    generation += 1
    pendingTask = task
    const p = new Promise((resolve) => {
      waiters.push(resolve)
    })
    void flush()
    return p
  }

  function dispose() {
    disposed = true
    generation += 1
    pendingTask = null
    const currentWaiters = waiters
    waiters = []
    for (const resolve of currentWaiters) resolve()
  }

  return {
    schedule,
    dispose,
    getGeneration: () => generation,
    isInProgress: () => inProgress,
  }
}
