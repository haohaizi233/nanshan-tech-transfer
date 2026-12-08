const MAX_CACHE_ENTRIES = 24
const DEFAULT_TTL_MS = 5 * 60 * 1000
const positionCache = new Map()

export function buildPositionCacheKey({
  sessionIdentity = '',
  authzEpoch = 0,
  layoutVersion = 1,
  layoutType = 'force',
  centerId = '',
  graphSignature = '',
}) {
  return `${sessionIdentity}:${authzEpoch}:v${layoutVersion}:${layoutType}:${centerId || ''}:${graphSignature}`
}

export function getCachedPositions(key, { now = Date.now() } = {}) {
  const entry = positionCache.get(key)
  if (!entry) return null
  if (now >= entry.expiresAt) {
    positionCache.delete(key)
    return null
  }
  // LRU touch
  positionCache.delete(key)
  positionCache.set(key, entry)
  return entry.positions
}

export function setCachedPositions(key, positions, { ttlMs = DEFAULT_TTL_MS, now = Date.now() } = {}) {
  if (!key || !(positions instanceof Map) || positions.size === 0) return
  if (positionCache.has(key)) {
    positionCache.delete(key)
  } else if (positionCache.size >= MAX_CACHE_ENTRIES) {
    const oldestKey = positionCache.keys().next().value
    if (oldestKey !== undefined) positionCache.delete(oldestKey)
  }
  positionCache.set(key, {
    positions,
    expiresAt: now + Math.max(1000, ttlMs),
  })
}

export function clearPositionCache() {
  positionCache.clear()
}

export function getPositionCacheSize() {
  return positionCache.size
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('nanshan-admin-session-changed', clearPositionCache)
  window.addEventListener('nanshan-admin-session-cleared', clearPositionCache)
  window.addEventListener('nanshan-admin-authz-changed', clearPositionCache)
}
