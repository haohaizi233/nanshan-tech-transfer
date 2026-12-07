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

export const DEFAULT_BUSINESS_TIMEZONE = 'Asia/Shanghai'

export function isValidFiniteNumber(value) {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean' || Array.isArray(value) || typeof value === 'object') {
    return false
  }
  const n = Number(value)
  return Number.isFinite(n)
}

export function isValidNonNegativeInteger(value) {
  if (typeof value !== 'number') {
    return false
  }
  return Number.isFinite(value) && Number.isSafeInteger(value) && value >= 0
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

const DATE_ONLY_PATTERN = /^\d{4}-\d{2}-\d{2}$/
const TZ_FORMATTER_CACHE = new Map()

function resolveIntlFormatter(timezone) {
  const tz = String(timezone || DEFAULT_BUSINESS_TIMEZONE).trim() || DEFAULT_BUSINESS_TIMEZONE
  if (TZ_FORMATTER_CACHE.has(tz)) {
    return TZ_FORMATTER_CACHE.get(tz)
  }
  try {
    const formatter = new Intl.DateTimeFormat('en-CA', {
      timeZone: tz,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      hourCycle: 'h23',
    })
    TZ_FORMATTER_CACHE.set(tz, formatter)
    return formatter
  } catch {
    if (tz !== DEFAULT_BUSINESS_TIMEZONE) {
      return resolveIntlFormatter(DEFAULT_BUSINESS_TIMEZONE)
    }
    return null
  }
}

export function formatDateTime(
  value,
  { timezone = DEFAULT_BUSINESS_TIMEZONE, fallback = '未检测', invalidFallback = '时间不可用' } = {},
) {
  if (value === null || value === undefined) return fallback
  const text = String(value).trim()
  if (!text) return fallback
  if (DATE_ONLY_PATTERN.test(text)) {
    return text
  }

  const parsed = new Date(text)
  if (Number.isNaN(parsed.getTime())) {
    return invalidFallback
  }

  const formatter = resolveIntlFormatter(timezone)
  if (!formatter) {
    return invalidFallback
  }

  const parts = {}
  for (const part of formatter.formatToParts(parsed)) {
    if (part.type !== 'literal') {
      parts[part.type] = part.value
    }
  }
  const hour = parts.hour === '24' ? '00' : parts.hour
  return `${parts.year}-${parts.month}-${parts.day} ${hour}:${parts.minute}:${parts.second}`
}

export function formatDateRange(start, end) {
  if (start && end) return `${start} 至 ${end}`
  if (start) return `${start} 起`
  if (end) return `截至 ${end}`
  return ''
}
