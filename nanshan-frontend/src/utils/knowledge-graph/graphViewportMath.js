/**
 * 图谱视口数学（纯函数，可单测）。
 *
 * 明确区分三个概念：
 * 1. 图谱布局：节点在图坐标系（世界坐标）中的位置；
 * 2. 渲染容器：Canvas 的实际宽高；
 * 3. 相机视口：世界坐标 → 屏幕坐标的缩放与平移。
 *
 * 本模块只处理 1 与 3 之间的数学关系，不触碰 G6 实例。
 */

export const DEFAULT_VIEWPORT_PADDING = Object.freeze({ top: 36, right: 44, bottom: 52, left: 44 })
export const MIN_FIT_SCALE = 0.08
export const MAX_FIT_SCALE = 2.2
/** 单节点 / 极小包围盒不允许无限放大 */
export const SINGLE_NODE_MAX_SCALE = 1.6
/** 容器可用尺寸低于该值视为隐藏或尚未布局 */
export const MIN_USABLE_SIZE = 40

function toFiniteNumber(value, fallback = null) {
  const num = Number(value)
  return Number.isFinite(num) ? num : fallback
}

export function isUsableSize(width, height, min = MIN_USABLE_SIZE) {
  const w = toFiniteNumber(width, 0)
  const h = toFiniteNumber(height, 0)
  return w >= min && h >= min
}

export function clampScale(scale, min = MIN_FIT_SCALE, max = MAX_FIT_SCALE) {
  const value = toFiniteNumber(scale, min)
  return Math.max(min, Math.min(max, value))
}

/**
 * 计算可见节点的世界坐标包围盒。
 *
 * 考虑节点实际半径、边框、标签空间与视觉安全边距：
 * - 隐藏节点（hiddenNodeIds）不参与；
 * - 非有限坐标节点不参与（并在 stats 中计数）；
 * - 单节点时返回零宽高包围盒（由 computeFitScale 特判）。
 */
export function computeGraphBounds(nodes = [], options = {}) {
  const {
    hiddenNodeIds = new Set(),
    labelPadding = 26,
    borderPadding = 6,
    extraMargin = 0,
  } = options

  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  let counted = 0
  let skippedNonFinite = 0
  let skippedHidden = 0

  for (const node of nodes || []) {
    const id = String(node?.id ?? '')
    if (id && hiddenNodeIds.has(id)) {
      skippedHidden += 1
      continue
    }
    const style = node?.style || {}
    const x = toFiniteNumber(style.x)
    const y = toFiniteNumber(style.y)
    if (x === null || y === null) {
      skippedNonFinite += 1
      continue
    }
    const size = toFiniteNumber(style.size, 38)
    // 节点半径 + 边框 + 标签占位（标签位于节点下方时下方留白更多）
    const radiusX = size / 2 + borderPadding + labelPadding
    const radiusY = size / 2 + borderPadding + labelPadding * 1.15
    minX = Math.min(minX, x - radiusX)
    minY = Math.min(minY, y - radiusY)
    maxX = Math.max(maxX, x + radiusX)
    maxY = Math.max(maxY, y + radiusY)
    counted += 1
  }

  if (counted === 0) {
    return {
      empty: true,
      minX: 0,
      minY: 0,
      maxX: 0,
      maxY: 0,
      width: 0,
      height: 0,
      centerX: 0,
      centerY: 0,
      counted,
      skippedNonFinite,
      skippedHidden,
    }
  }

  const margin = Math.max(0, extraMargin)
  minX -= margin
  minY -= margin
  maxX += margin
  maxY += margin

  return {
    empty: false,
    minX,
    minY,
    maxX,
    maxY,
    width: maxX - minX,
    height: maxY - minY,
    centerX: (minX + maxX) / 2,
    centerY: (minY + maxY) / 2,
    counted,
    skippedNonFinite,
    skippedHidden,
    single: counted === 1,
  }
}

/**
 * 计算把包围盒装进容器所需的缩放比例。
 *
 * fitScale = min(availableWidth / boundsWidth, availableHeight / boundsHeight)
 * 结果限制在 [minScale, maxScale]，单节点 / 极小包围盒额外限制放大上限。
 */
export function computeFitScale(bounds, container = {}, options = {}) {
  const {
    padding = DEFAULT_VIEWPORT_PADDING,
    minScale = MIN_FIT_SCALE,
    maxScale = MAX_FIT_SCALE,
    singleNodeMaxScale = SINGLE_NODE_MAX_SCALE,
  } = options

  const containerWidth = toFiniteNumber(container.width, 0)
  const containerHeight = toFiniteNumber(container.height, 0)
  if (!isUsableSize(containerWidth, containerHeight)) return null

  const padTop = toFiniteNumber(padding.top, 0)
  const padRight = toFiniteNumber(padding.right, 0)
  const padBottom = toFiniteNumber(padding.bottom, 0)
  const padLeft = toFiniteNumber(padding.left, 0)
  const availableWidth = containerWidth - padLeft - padRight
  const availableHeight = containerHeight - padTop - padBottom
  if (availableWidth <= 0 || availableHeight <= 0) return null

  if (!bounds || bounds.empty) return null

  // 极小包围盒保护：低于 24 世界单位视为退化，按 24 计算避免无限放大
  const boundsWidth = Math.max(bounds.width, 24)
  const boundsHeight = Math.max(bounds.height, 24)

  const fitScale = Math.min(availableWidth / boundsWidth, availableHeight / boundsHeight)

  const effectiveMax = bounds.single ? Math.min(maxScale, singleNodeMaxScale) : maxScale
  return clampScale(fitScale, minScale, effectiveMax)
}

/**
 * 解析容器尺寸变化后应采取的相机动作。
 *
 * - 尺寸不可用（隐藏 / 为 0）→ 'ignore'
 * - 尺寸未变化 → 'ignore'
 * - 原因为布局/全屏进入/全屏退出等 → 交给调用方按事件策略处理（'decide'）
 * - 普通窗口缩放 / 侧栏开合 → 'keepCenter'（保持观察中心，不重置视口）
 */
export function resolveResizeAction(prevSize, nextSize, reason = 'container-resize') {
  const prevW = toFiniteNumber(prevSize?.width, 0)
  const prevH = toFiniteNumber(prevSize?.height, 0)
  const nextW = toFiniteNumber(nextSize?.width, 0)
  const nextH = toFiniteNumber(nextSize?.height, 0)

  if (!isUsableSize(nextW, nextH)) return 'ignore'
  if (prevW === nextW && prevH === nextH) return 'ignore'

  if (
    reason === 'layout-changed' ||
    reason === 'data-loaded' ||
    reason === 'fullscreen-enter' ||
    reason === 'fullscreen-exit' ||
    reason === 'manual-fit'
  ) {
    return 'decide'
  }
  return 'keepCenter'
}

/**
 * LOD 分级（多级 + 阈值滞回，防止缩放临界点标签闪烁）。
 *
 * 返回 0（全局概览）/ 1（正常探索）/ 2（细节观察）。
 * 阈值滞回：进入下一级需要越过进入阈值，回落到上一级需要越过退出阈值。
 */
export const LOD_ENTER_ZOOM = Object.freeze({ 1: 0.5, 2: 0.95 })
export const LOD_EXIT_ZOOM = Object.freeze({ 1: 0.42, 2: 0.85 })

export function resolveLodLevel({ zoom = 1, nodeCount = 0, prevLevel = 1 }) {
  const z = toFiniteNumber(zoom, 1)
  const count = Math.max(0, toFiniteNumber(nodeCount, 0))
  let level = prevLevel

  if (count > 220) {
    // 超大图强制进入概览级，避免标签遮挡
    level = 0
    return level
  }

  if (level === 0) {
    if (z >= LOD_ENTER_ZOOM[1]) level = 1
    if (z >= LOD_ENTER_ZOOM[2]) level = 2
    return level
  }
  if (level === 1) {
    if (z < LOD_EXIT_ZOOM[1]) level = 0
    else if (z >= LOD_ENTER_ZOOM[2]) level = 2
    return level
  }
  // level === 2
  if (z < LOD_EXIT_ZOOM[1]) level = 0
  else if (z < LOD_EXIT_ZOOM[2]) level = 1
  return level
}

/**
 * 标签优先级：路径 / AI 证据高亮 > 选中 > Hover > 普通 > 非相关弱化。
 * 返回节点标签是否应在当前 LOD 下可见。
 *
 * - LOD 0（全局概览）：中心 / 选中 / 高亮证据 / hover / 少量重要节点（importance >= 0.5 且 hop <= 1）
 * - LOD 1（正常探索）：中心、重点一跳、按屏幕空间显示普通一跳标签、选中与高亮
 * - LOD 2（细节观察）：更多可见节点标签
 */
export function shouldShowNodeLabel(
  node,
  { lodLevel = 1, hoverNodeId = null, selectedNodeId = null, highlightNodeIds = null } = {},
) {
  if (!node) return false
  const data = node.data || {}
  const id = String(node.id ?? '')

  const isHighlight = highlightNodeIds
    ? (highlightNodeIds.has?.(id) || (Array.isArray(highlightNodeIds) && highlightNodeIds.includes(id)))
    : Number(data.labelPriority || 0) >= 3
  if (isHighlight) return true
  if (selectedNodeId && id === String(selectedNodeId)) return true
  if (hoverNodeId && id === String(hoverNodeId)) return true

  const hop = Number(data.hop ?? 1)
  const importance = Number(data.importance ?? 0)

  if (lodLevel >= 2) return true
  if (lodLevel === 1) return hop <= 1
  // LOD 0：仅少量重要节点
  return hop <= 0 || (hop === 1 && importance >= 0.5)
}

/**
 * 视口快照：保存 / 恢复用（全屏进入退出）。
 */
export function captureViewportSnapshot({ zoom = 1, worldCenter = null } = {}) {
  return {
    zoom: toFiniteNumber(zoom, 1),
    worldCenter: worldCenter && Number.isFinite(worldCenter.x) && Number.isFinite(worldCenter.y)
      ? { x: worldCenter.x, y: worldCenter.y }
      : null,
  }
}
