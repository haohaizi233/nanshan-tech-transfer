<script setup>
import { nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref } from 'vue'
import { computeSmartColumnWidths } from '../utils/smartTableLayout.js'
import { recordSmartTableLayout } from '../utils/adminPerfMonitor.js'

const props = defineProps({
  mode: { type: String, default: 'auto' }, // 'auto' | 'fixed'
  sampleRows: { type: Number, default: 15 },
  dataVersion: { type: [String, Number], default: '' },
  columnsVersion: { type: [String, Number], default: '' },
})

const wrapRef = ref(null)
const tooltipRef = ref(null)
const tooltipVisible = ref(false)
const tooltipText = ref('')
const tooltipStyle = ref({
  top: '0px',
  left: '0px',
  transform: 'translate(-50%, -100%)'
})

let resizeObserver = null
let mutationObserver = null
let rafId = 0
let isApplying = false
let isActive = true
let listenersAttached = false
let canvasCtx = null
let activeCell = null
let lastContainerWidth = 0
let lastAppliedWidths = []
let lastRowSignature = ''
const textWidthCache = new Map()

const getCanvasContext = (font) => {
  if (!canvasCtx && typeof document !== 'undefined') {
    const canvas = document.createElement('canvas')
    canvasCtx = canvas.getContext('2d')
  }
  if (canvasCtx && font) {
    canvasCtx.font = font
  }
  return canvasCtx
}

const measureTextWidth = (text, font) => {
  const clean = String(text || '').replace(/\s+/g, ' ').trim()
  if (!clean) return 0
  const key = `${font || ''}|${clean}`
  const cached = textWidthCache.get(key)
  if (cached !== undefined) return cached
  const ctx = getCanvasContext(font)
  const w = !ctx ? clean.length * 13 : Math.ceil(ctx.measureText(clean).width)
  if (textWidthCache.size >= 2000) {
    textWidthCache.clear()
  }
  textWidthCache.set(key, w)
  return w
}

const getCellFont = (el, fallbackFont) => {
  if (!el || typeof window === 'undefined') return fallbackFont
  const cs = window.getComputedStyle(el)
  return `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`
}

const measureCellIntrinsicWidth = (cell, bodyFont, padCache) => {
  const buttons = cell.querySelectorAll('button, a')
  if (buttons.length > 0) {
    let total = 0
    buttons.forEach((btn, i) => {
      const btnKey = btn.className || 'btn'
      let cachedStyle = padCache.get(btnKey)
      if (!cachedStyle) {
        const btnFont = getCellFont(btn, bodyFont)
        const cs = window.getComputedStyle(btn)
        const pad =
          (parseFloat(cs.paddingLeft) || 0) +
          (parseFloat(cs.paddingRight) || 0) +
          (parseFloat(cs.borderLeftWidth) || 0) +
          (parseFloat(cs.borderRightWidth) || 0)
        cachedStyle = { btnFont, pad }
        padCache.set(btnKey, cachedStyle)
      }
      const labelW = measureTextWidth(btn.textContent, cachedStyle.btnFont)
      total += Math.max(btn.offsetWidth || 0, labelW + cachedStyle.pad)
      if (i > 0) total += 14
    })
    return total + 6
  }

  const text = (cell.textContent || '').replace(/\s+/g, ' ').trim()
  const textW = measureTextWidth(text, bodyFont)
  // 若单元格内包含状态徽章/圆点/标签等装饰元素，预留少量额外内边距
  const hasBadge = Boolean(cell.querySelector('span, i, svg'))
  return textW + (hasBadge ? 22 : 0)
}

const applyLayout = (force = false) => {
  if (isApplying || !isActive) return
  if (typeof document !== 'undefined' && document.documentElement.dataset.sidebarAnimating === '1') return
  const wrap = wrapRef.value
  if (!wrap) return
  const table = wrap.querySelector('table')
  if (!table) return

  // Phase 1: DOM Reads
  const wrapCs = window.getComputedStyle(wrap)
  const containerWidth = Math.floor(
    wrap.clientWidth - (parseFloat(wrapCs.paddingLeft) || 0) - (parseFloat(wrapCs.paddingRight) || 0)
  )
  if (containerWidth <= 0) return

  const headerCells = Array.from(table.querySelectorAll('thead tr:first-child th'))
  if (!headerCells.length) return

  const allBodyRows = Array.from(table.querySelectorAll('tbody tr')).filter((tr) => {
    const cells = tr.querySelectorAll('td')
    if (!cells.length) return false
    if (cells.length === 1 && Number(cells[0].getAttribute('colspan') || 1) > 1) return false
    return true
  })
  const headerTextSig = headerCells.map((th) => (th.textContent || '').trim()).join('|')
  const rowCount = allBodyRows.length
  const sampleIndices = rowCount === 0
    ? []
    : [...new Set([0, Math.floor(rowCount / 2), rowCount - 1])]
  const rowSampleSig = sampleIndices
    .map((idx) => {
      const tr = allBodyRows[idx]
      const btns = Array.from(tr.querySelectorAll('button, a'))
        .map((b) => (b.textContent || '').trim())
        .join(',')
      return `${idx}:${(tr.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 64)}[${btns}]`
    })
    .join(';')
  const rowSignature = `${props.columnsVersion}:${props.dataVersion}:${headerCells.length}:${headerTextSig}:${rowCount}:${rowSampleSig}`
  if (!force && props.mode === 'fixed' && lastContainerWidth === containerWidth && lastRowSignature === rowSignature) {
    return
  }

  isApplying = true
  try {
    const sampleLimit = Math.max(5, Number(props.sampleRows) || 15)
    const sampledRows = allBodyRows.slice(0, sampleLimit)
    const sampleCell = sampledRows[0]?.querySelector('td') || headerCells[0]
    const bodyFont = getCellFont(sampleCell, '13px "Microsoft YaHei", sans-serif')
    const headerFont = getCellFont(headerCells[0], '600 13px "Microsoft YaHei", sans-serif')
    const padCache = new Map()

    const colSpecs = headerCells.map((th, colIdx) => {
      const headerText = (th.textContent || '').replace(/\s+/g, ' ').trim()
      const headerWidth = measureTextWidth(headerText, headerFont)

      const contentWidths = []
      let hasButtons = false
      for (const tr of sampledRows) {
        const td = tr.children[colIdx]
        if (!td) continue
        if (td.querySelector('button, a')) {
          hasButtons = true
        }
        contentWidths.push(measureCellIntrinsicWidth(td, bodyFont, padCache))
      }

      const cs = window.getComputedStyle(th)
      const hPad = (parseFloat(cs.paddingLeft) || 12) + (parseFloat(cs.paddingRight) || 12)
      const isEdge = colIdx === 0 || colIdx === headerCells.length - 1

      return {
        headerText,
        headerWidth,
        contentWidths,
        hasButtons,
        padding: Math.max(isEdge ? 30 : 22, Math.round(hPad))
      }
    })

    const { widths, specs } = computeSmartColumnWidths(
      colSpecs,
      containerWidth
    )

    const rowSigChanged = lastRowSignature !== rowSignature
    const widthsUnchanged =
      !force &&
      !rowSigChanged &&
      lastContainerWidth === containerWidth &&
      widths.length === lastAppliedWidths.length &&
      widths.every((w, i) => w === lastAppliedWidths[i])

    lastContainerWidth = containerWidth
    lastRowSignature = rowSignature
    if (widthsUnchanged) return

    const widthsChanged =
      force ||
      widths.length !== lastAppliedWidths.length ||
      widths.some((w, i) => w !== lastAppliedWidths[i])

    if (widthsChanged) {
      lastAppliedWidths = [...widths]
      recordSmartTableLayout()

      // Phase 2: DOM Writes (colgroup & widths)
      let colgroup = table.querySelector(':scope > colgroup[data-smart-colgroup]')
      if (!colgroup) {
        colgroup = document.createElement('colgroup')
        colgroup.setAttribute('data-smart-colgroup', 'true')
        table.insertBefore(colgroup, table.firstChild)
      }

      while (colgroup.children.length > widths.length) {
        colgroup.removeChild(colgroup.lastChild)
      }
      widths.forEach((w, idx) => {
        let col = colgroup.children[idx]
        if (!col) {
          col = document.createElement('col')
          colgroup.appendChild(col)
        }
        const nextW = `${w}px`
        if (col.style.width !== nextW) col.style.width = nextW

        const th = headerCells[idx]
        if (th) {
          if (th.style.width !== nextW) th.style.width = nextW
          if (th.style.minWidth !== '0') th.style.minWidth = '0'
          if (th.style.maxWidth !== 'none') th.style.maxWidth = 'none'
        }
      })

      if (table.style.tableLayout !== 'fixed') table.style.tableLayout = 'fixed'
      if (table.style.width !== '100%') table.style.width = '100%'
      if (table.style.minWidth !== '0') table.style.minWidth = '0'
      if (table.style.maxWidth !== '100%') table.style.maxWidth = '100%'
    }

    headerCells.forEach((th) => {
      if (!th.hasAttribute('data-smart-ellipsis')) th.setAttribute('data-smart-ellipsis', 'true')
    })

    for (const tr of allBodyRows) {
      const cells = Array.from(tr.children)
      cells.forEach((td, idx) => {
        const isSpanRow = Number(td.getAttribute('colspan') || 1) > 1
        const noEllipsis = isSpanRow || (specs[idx] && specs[idx].noEllipsis)
        if (noEllipsis) {
          if (td.hasAttribute('data-smart-ellipsis')) td.removeAttribute('data-smart-ellipsis')
          if (!td.hasAttribute('data-smart-no-ellipsis')) td.setAttribute('data-smart-no-ellipsis', 'true')
        } else {
          if (td.hasAttribute('data-smart-no-ellipsis')) td.removeAttribute('data-smart-no-ellipsis')
          if (!td.hasAttribute('data-smart-ellipsis')) td.setAttribute('data-smart-ellipsis', 'true')
        }
      })
    }
  } finally {
    isApplying = false
  }
}

const scheduleLayout = (force = false) => {
  if (isApplying || !isActive) return
  if (typeof document !== 'undefined' && document.documentElement.dataset.sidebarAnimating === '1') return
  if (rafId) cancelAnimationFrame(rafId)
  rafId = requestAnimationFrame(() => {
    rafId = 0
    applyLayout(force)
  })
}

const isCellTruncated = (cell) => {
  if (!cell) return false
  if (cell.scrollWidth > cell.clientWidth + 1) return true
  const inner = cell.querySelector('span, div, p')
  if (inner && inner.scrollWidth > inner.clientWidth + 1) return true
  return false
}

const hideTooltip = () => {
  tooltipVisible.value = false
  activeCell = null
}

const positionTooltip = async (cell) => {
  const rect = cell.getBoundingClientRect()
  const vw = window.innerWidth
  let left = rect.left + rect.width / 2
  let top = rect.top - 8
  let placement = 'top'

  tooltipStyle.value = {
    top: `${top}px`,
    left: `${left}px`,
    transform: 'translate(-50%, -100%)'
  }

  await nextTick()
  const tipEl = tooltipRef.value
  if (!tipEl) return

  const tipRect = tipEl.getBoundingClientRect()
  const halfW = tipRect.width / 2
  const minLeft = 12 + halfW
  const maxLeft = vw - 12 - halfW
  if (maxLeft >= minLeft) {
    left = Math.max(minLeft, Math.min(left, maxLeft))
  } else {
    left = vw / 2
  }

  if (rect.top - tipRect.height - 12 < 8) {
    placement = 'bottom'
    top = rect.bottom + 8
  }

  tooltipStyle.value = {
    top: `${top}px`,
    left: `${left}px`,
    transform: placement === 'top' ? 'translate(-50%, -100%)' : 'translate(-50%, 0)'
  }
}

const handleMouseOver = (event) => {
  const cell = event.target?.closest?.('td[data-smart-ellipsis="true"], th[data-smart-ellipsis="true"]')
  if (!cell || !wrapRef.value?.contains(cell)) return
  if (cell === activeCell) return

  // 屏蔽原生 title，避免出现双层提示框
  const nativeTitle = cell.getAttribute('title')
  if (nativeTitle) {
    cell.dataset.smartTitle = nativeTitle
    cell.removeAttribute('title')
  }

  if (!isCellTruncated(cell)) {
    hideTooltip()
    return
  }

  const fullText = (cell.dataset.smartTitle || cell.innerText || cell.textContent || '').trim()
  if (!fullText || fullText === '-') {
    hideTooltip()
    return
  }

  activeCell = cell
  tooltipText.value = fullText
  tooltipVisible.value = true
  positionTooltip(cell)
}

const handleMouseOut = (event) => {
  if (!activeCell) return
  const related = event.relatedTarget
  if (related && activeCell.contains(related)) return
  const nextCell = related?.closest?.('td[data-smart-ellipsis="true"], th[data-smart-ellipsis="true"]')
  if (nextCell === activeCell) return
  hideTooltip()
}

const onSidebarSettled = () => {
  if (isActive) scheduleLayout(true)
}

const isInternalColgroupNode = (node) => {
  if (!node || node.nodeType !== 1) return false
  const tag = node.tagName
  if (tag === 'COLGROUP' && node.hasAttribute('data-smart-colgroup')) return true
  if (tag === 'COL' && node.parentElement?.hasAttribute?.('data-smart-colgroup')) return true
  return false
}

const startObservers = () => {
  if (typeof ResizeObserver !== 'undefined' && wrapRef.value && !resizeObserver) {
    resizeObserver = new ResizeObserver((entries) => {
      if (!isActive) return
      if (document.documentElement.dataset.sidebarAnimating === '1') return
      const width = Math.floor(entries?.[0]?.contentRect?.width || 0)
      if (width <= 0 || Math.abs(width - lastContainerWidth) < 2) return
      hideTooltip()
      scheduleLayout()
    })
    resizeObserver.observe(wrapRef.value)
  }

  if (typeof MutationObserver !== 'undefined' && wrapRef.value && !mutationObserver) {
    mutationObserver = new MutationObserver((mutations) => {
      if (isApplying || !isActive) return
      const hasRelevant = mutations.some((m) => {
        const target = m.target
        if (target?.closest?.('colgroup[data-smart-colgroup]')) return false
        if (m.type === 'childList') {
          const changed = [...m.addedNodes, ...m.removedNodes]
          if (changed.length > 0 && changed.every(isInternalColgroupNode)) return false
          return true
        }
        return m.type === 'characterData'
      })
      if (hasRelevant) {
        scheduleLayout()
      }
    })
    mutationObserver.observe(wrapRef.value, {
      childList: true,
      subtree: true,
      characterData: true
    })
  }
}

const attachWindowListeners = () => {
  if (listenersAttached || typeof window === 'undefined') return
  listenersAttached = true
  window.addEventListener('nanshan-sidebar-settled', onSidebarSettled)
  window.addEventListener('scroll', hideTooltip, true)
}

const detachWindowListeners = () => {
  if (!listenersAttached || typeof window === 'undefined') return
  listenersAttached = false
  window.removeEventListener('nanshan-sidebar-settled', onSidebarSettled)
  window.removeEventListener('scroll', hideTooltip, true)
}

const stopObservers = () => {
  if (rafId) {
    cancelAnimationFrame(rafId)
    rafId = 0
  }
  resizeObserver?.disconnect()
  resizeObserver = null
  mutationObserver?.disconnect()
  mutationObserver = null
}

onMounted(() => {
  isActive = true
  scheduleLayout()
  startObservers()
  attachWindowListeners()
})

onActivated(() => {
  isActive = true
  startObservers()
  attachWindowListeners()
  scheduleLayout()
})

onDeactivated(() => {
  isActive = false
  hideTooltip()
  stopObservers()
  detachWindowListeners()
})

onBeforeUnmount(() => {
  isActive = false
  hideTooltip()
  stopObservers()
  detachWindowListeners()
  textWidthCache.clear()
})
</script>

<template>
  <div
    ref="wrapRef"
    class="smart-table-wrap"
    @mouseover="handleMouseOver"
    @mouseout="handleMouseOut"
  >
    <slot />

    <Teleport to="body">
      <div
        v-show="tooltipVisible"
        ref="tooltipRef"
        class="smart-table-tooltip"
        :style="tooltipStyle"
        role="tooltip"
      >
        {{ tooltipText }}
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.smart-table-wrap {
  width: 100%;
  padding-inline: var(--smart-table-gutter, 12px);
  overflow-x: hidden;
  box-sizing: border-box;
}

.smart-table-wrap :deep(table) {
  width: 100% !important;
  min-width: 0 !important;
  max-width: 100% !important;
  table-layout: fixed !important;
  border-collapse: collapse;
}

.smart-table-wrap :deep(th:first-child),
.smart-table-wrap :deep(td:first-child) {
  padding-left: var(--smart-table-edge-padding, 16px) !important;
}

.smart-table-wrap :deep(th:last-child),
.smart-table-wrap :deep(td:last-child) {
  padding-right: var(--smart-table-edge-padding, 16px) !important;
}

.smart-table-wrap :deep(th[data-smart-ellipsis="true"]),
.smart-table-wrap :deep(td[data-smart-ellipsis="true"]) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.smart-table-wrap :deep(td[data-smart-no-ellipsis="true"]) {
  overflow: visible;
  white-space: nowrap;
}
</style>

<style>
.smart-table-tooltip {
  position: fixed;
  z-index: 9999;
  max-width: 420px;
  padding: 8px 12px;
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.94);
  color: #f8fafc;
  font-size: 12.5px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  box-shadow: 0 10px 25px rgba(15, 23, 42, 0.24);
  pointer-events: none;
}
</style>
