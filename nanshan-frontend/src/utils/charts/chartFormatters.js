/**
 * 图表数值、日期、百分比与安全 HTML 格式化工具。
 * 严格区分 0（真实统计值）、null/undefined（缺失/不可计算）与 uncollected（未采集）。
 */

const HTML_ESCAPE_MAP = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

export function escapeHtml(value) {
  if (value === null || value === undefined) return ''
  return String(value).replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch])
}

export function isValidFiniteNumber(value) {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') {
    return false
  }
  const n = Number(value)
  return Number.isFinite(n)
}

export function formatNumber(value, { fallback = '暂无数据', uncollected = false } = {}) {
  if (uncollected) return '尚未采集'
  if (!isValidFiniteNumber(value)) return fallback
  return Number(value).toLocaleString()
}

export function formatCompactAxis(value) {
  if (!isValidFiniteNumber(value)) return ''
  const n = Number(value)
  if (Math.abs(n) >= 100000) {
    const w = n / 10000
    return Number.isInteger(w) ? `${w}万` : `${w.toFixed(1)}万`
  }
  if (Math.abs(n) >= 10000) {
    const k = n / 1000
    return Number.isInteger(k) ? `${k}k` : `${k.toFixed(1)}k`
  }
  return n.toLocaleString()
}

export function formatRate(value, { fallback = '暂无数据', uncomputable = false, uncollected = false } = {}) {
  if (uncollected) return '尚未采集'
  if (!isValidFiniteNumber(value)) {
    return uncomputable ? '不可计算' : fallback
  }
  return `${(Number(value) * 100).toFixed(1)}%`
}

export function formatMs(value, { fallback = '暂无数据' } = {}) {
  if (!isValidFiniteNumber(value)) return fallback
  return `${Math.round(Number(value)).toLocaleString()} ms`
}

export function formatDateTime(value, { fallback = '未检测' } = {}) {
  if (!value) return fallback
  const text = String(value).trim()
  if (!text) return fallback
  return text.replace('T', ' ').slice(0, 19)
}

export function formatDateRange(start, end) {
  if (start && end) return `${start} 至 ${end}`
  if (start) return `${start} 起`
  if (end) return `截至 ${end}`
  return ''
}
