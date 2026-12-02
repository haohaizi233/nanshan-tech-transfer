<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { computeSmartColumnWidths } from '../utils/smartTableLayout.js'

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
let canvasCtx = null
let activeCell = null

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
  const ctx = getCanvasContext(font)
  if (!ctx) return clean.length * 13
  return Math.ceil(ctx.measureText(clean).width)
}

const getCellFont = (el, fallbackFont) => {
  if (!el || typeof window === 'undefined') return fallbackFont
  const cs = window.getComputedStyle(el)
  return `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`
}

const measureCellIntrinsicWidth = (cell, bodyFont) => {
  const buttons = cell.querySelectorAll('button, a')
  if (buttons.length > 0) {
    let total = 0
    buttons.forEach((btn, i) => {
      const btnFont = getCellFont(btn, bodyFont)
      const labelW = measureTextWidth(btn.innerText || btn.textContent, btnFont)
      const cs = window.getComputedStyle(btn)
      const pad =
        (parseFloat(cs.paddingLeft) || 0) +
        (parseFloat(cs.paddingRight) || 0) +
        (parseFloat(cs.borderLeftWidth) || 0) +
        (parseFloat(cs.borderRightWidth) || 0)
      total += Math.max(btn.offsetWidth || 0, labelW + pad)
      if (i > 0) total += 14
    })
    return total + 6
  }

  const text = (cell.innerText || cell.textContent || '').replace(/\s+/g, ' ').trim()
  const textW = measureTextWidth(text, bodyFont)
  // 若单元格内包含状态徽章/圆点/标签等装饰元素，预留少量额外内边距
  const hasBadge = Boolean(cell.querySelector('span, i, svg'))
  return textW + (hasBadge ? 22 : 0)
}

const applyLayout = () => {
  if (isApplying) return
  const wrap = wrapRef.value
  if (!wrap) return
  const table = wrap.querySelector('table')
  if (!table) return

  const wrapCs = window.getComputedStyle(wrap)
  const containerWidth = Math.floor(
    wrap.clientWidth - (parseFloat(wrapCs.paddingLeft) || 0) - (parseFloat(wrapCs.paddingRight) || 0)
  )
  if (containerWidth <= 0) return

  const headerCells = Array.from(table.querySelectorAll('thead tr:first-child th'))
  if (!headerCells.length) return

  isApplying = true
  try {
    const sampleCell = table.querySelector('tbody td') || headerCells[0]
    const bodyFont = getCellFont(sampleCell, '13px "Microsoft YaHei", sans-serif')
    const headerFont = getCellFont(headerCells[0], '600 13px "Microsoft YaHei", sans-serif')

    const bodyRows = Array.from(table.querySelectorAll('tbody tr')).filter((tr) => {
      const cells = tr.querySelectorAll('td')
      if (!cells.length) return false
      if (cells.length === 1 && Number(cells[0].getAttribute('colspan') || 1) > 1) return false
      return true
    })

    const colSpecs = headerCells.map((th, colIdx) => {
      const headerText = (th.innerText || th.textContent || '').replace(/\s+/g, ' ').trim()
      const headerWidth = measureTextWidth(headerText, headerFont)

      const contentWidths = []
      let hasButtons = false
      for (const tr of bodyRows) {
        const td = tr.children[colIdx]
        if (!td) continue
        if (td.querySelector('button, a')) {
          hasButtons = true
        }
        contentWidths.push(measureCellIntrinsicWidth(td, bodyFont))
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
      col.style.width = `${w}px`

      const th = headerCells[idx]
      if (th) {
        th.style.width = `${w}px`
        th.style.minWidth = '0'
        th.style.maxWidth = 'none'
      }
    })

    table.style.tableLayout = 'fixed'
    table.style.width = '100%'
    table.style.minWidth = '0'
    table.style.maxWidth = '100%'

    headerCells.forEach((th) => {
      th.setAttribute('data-smart-ellipsis', 'true')
    })

    for (const tr of table.querySelectorAll('tbody tr')) {
      const cells = Array.from(tr.children)
      cells.forEach((td, idx) => {
        const isSpanRow = Number(td.getAttribute('colspan') || 1) > 1
        const noEllipsis = isSpanRow || (specs[idx] && specs[idx].noEllipsis)
        if (noEllipsis) {
          td.removeAttribute('data-smart-ellipsis')
          td.setAttribute('data-smart-no-ellipsis', 'true')
        } else {
          td.removeAttribute('data-smart-no-ellipsis')
          td.setAttribute('data-smart-ellipsis', 'true')
        }
      })
    }
  } finally {
    isApplying = false
  }
}

const scheduleLayout = () => {
  if (isApplying) return
  if (rafId) cancelAnimationFrame(rafId)
  rafId = requestAnimationFrame(() => {
    rafId = 0
    applyLayout()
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

onMounted(() => {
  scheduleLayout()

  if (typeof ResizeObserver !== 'undefined' && wrapRef.value) {
    resizeObserver = new ResizeObserver(() => {
      hideTooltip()
      scheduleLayout()
    })
    resizeObserver.observe(wrapRef.value)
  }

  if (typeof MutationObserver !== 'undefined' && wrapRef.value) {
    mutationObserver = new MutationObserver(() => {
      if (!isApplying) {
        scheduleLayout()
      }
    })
    mutationObserver.observe(wrapRef.value, {
      childList: true,
      subtree: true,
      characterData: true
    })
  }

  window.addEventListener('scroll', hideTooltip, true)
})

onBeforeUnmount(() => {
  if (rafId) cancelAnimationFrame(rafId)
  resizeObserver?.disconnect()
  mutationObserver?.disconnect()
  window.removeEventListener('scroll', hideTooltip, true)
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
