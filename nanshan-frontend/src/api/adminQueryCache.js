import { api, getToken } from './client.js'
import { getAdminAccessMeta } from '../utils/adminAccess.js'

const MAX_CACHE_ENTRIES = 80
const queryCache = new Map()
const inflightQueries = new Map()

function stableSerializeParams(params) {
  if (!params || typeof params !== 'object') return ''
  const entries = Object.entries(params)
    .filter(([, v]) => v !== '' && v !== null && v !== undefined)
    .sort(([a], [b]) => a.localeCompare(b))
  return JSON.stringify(entries)
}

export function buildQueryCacheKey(path, params = {}, extra = {}) {
  const token = getToken() || ''
  const meta = getAdminAccessMeta()
  const authzVer = meta.authorizationVersion ?? ''
  return `${token}|v=${authzVer}|${path}|${stableSerializeParams(params)}|${JSON.stringify(extra)}`
}

function touchEntry(key, entry) {
  if (queryCache.has(key)) queryCache.delete(key)
  queryCache.set(key, entry)
  while (queryCache.size > MAX_CACHE_ENTRIES) {
    const oldestKey = queryCache.keys().next().value
    if (oldestKey !== undefined) queryCache.delete(oldestKey)
    else break
  }
}

export async function fetchCachedQuery(
  path,
  {
    params,
    ttlMs = 20_000,
    staleWhileRevalidate = true,
    tags = [],
    force = false,
    signal,
    skipErrorToast = false,
  } = {}
) {
  const key = buildQueryCacheKey(path, params)
  const now = Date.now()
  const existing = queryCache.get(key)

  const revalidate = () => {
    const flight = inflightQueries.get(key)
    if (flight) return flight
    const startToken = getToken()
    const promise = api(path, { params, signal, skipErrorToast })
      .then((data) => {
        if (startToken === getToken()) {
          touchEntry(key, {
            data,
            tags: Array.isArray(tags) ? [...tags] : [],
            fetchedAt: Date.now(),
            expiresAt: Date.now() + Math.max(0, ttlMs),
            path,
          })
        }
        return data
      })
      .finally(() => {
        if (inflightQueries.get(key) === promise) {
          inflightQueries.delete(key)
        }
      })
    inflightQueries.set(key, promise)
    return promise
  }

  if (!force && existing) {
    if (now < existing.expiresAt) {
      touchEntry(key, existing)
      return existing.data
    }
    if (staleWhileRevalidate) {
      void revalidate().catch(() => {})
      return existing.data
    }
  }

  return revalidate()
}

export function invalidateQueryTags(tags) {
  const tagSet = new Set(Array.isArray(tags) ? tags : [tags])
  for (const [key, entry] of queryCache.entries()) {
    if (entry.tags.some((t) => tagSet.has(t)) || tagSet.has(entry.path)) {
      queryCache.delete(key)
    }
  }
}

export function clearQueryCache() {
  queryCache.clear()
  inflightQueries.clear()
}

export function getQueryCacheStats() {
  return {
    size: queryCache.size,
    inflight: inflightQueries.size,
  }
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('nanshan-admin-session-cleared', clearQueryCache)
  window.addEventListener('nanshan-admin-session-changed', clearQueryCache)
  window.addEventListener('nanshan-admin-authz-changed', clearQueryCache)
  window.addEventListener('nanshan-admin-permissions-denied', clearQueryCache)
}
