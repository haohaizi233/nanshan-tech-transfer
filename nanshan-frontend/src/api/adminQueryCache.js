import { getCurrentInstance, onBeforeUnmount, ref, shallowRef } from 'vue'
import { api, getSessionGeneration, getSessionIdentity, getToken } from './client.js'
import { adminPermissionContext, authorizationEpoch, getAdminAccessMeta } from '../utils/adminAccess.js'
import { dispatchCacheInvalidated } from '../utils/adminEvents.js'

const MAX_CACHE_ENTRIES = 80
const MAX_ENTRY_BYTES = 512 * 1024
const MAX_TOTAL_BYTES = 8 * 1024 * 1024
const MAX_INFLIGHT = 24

const queryCache = new Map()
const inflightQueries = new Map()
const subscribers = new Map()
const tagGenerations = new Map()

let cacheGeneration = 1
let totalBytes = 0

function stableSerializeParams(params) {
  if (!params || typeof params !== 'object') return ''
  const entries = Object.entries(params)
    .filter(([, v]) => v !== '' && v !== null && v !== undefined)
    .sort(([a], [b]) => a.localeCompare(b))
  return JSON.stringify(entries)
}

function estimateBytes(data) {
  try {
    return JSON.stringify(data)?.length * 2 || 0
  } catch {
    return 0
  }
}

export function buildQueryCacheKey(path, params = {}, extra = {}) {
  const sessionIdentity = getSessionIdentity() || 'anon'
  const meta = getAdminAccessMeta()
  const ctx = adminPermissionContext.value || {}
  const authzVer = meta.authorizationVersion ?? ctx.authorizationVersion ?? ''
  const roleCode = ctx.roleCode || ''
  const dataScope = ctx.dataScope || ''
  const orgIds = Array.isArray(ctx.organizationIds)
    ? ctx.organizationIds.map((x) => String(x)).sort().join(',')
    : ''
  return `${sessionIdentity}|v=${authzVer}|r=${roleCode}|ds=${dataScope}|orgs=${orgIds}|${path}|${stableSerializeParams(params)}|${JSON.stringify(extra)}`
}

function evictEntry(key) {
  const existing = queryCache.get(key)
  if (!existing) return
  totalBytes = Math.max(0, totalBytes - (existing.bytes || 0))
  queryCache.delete(key)
}

function touchEntry(key, entry) {
  const bytes = entry.bytes ?? estimateBytes(entry.data)
  if (bytes > MAX_ENTRY_BYTES) {
    return false
  }
  evictEntry(key)
  const stored = { ...entry, bytes }
  queryCache.set(key, stored)
  totalBytes += bytes
  while (queryCache.size > MAX_CACHE_ENTRIES || totalBytes > MAX_TOTAL_BYTES) {
    const oldestKey = queryCache.keys().next().value
    if (oldestKey !== undefined) evictEntry(oldestKey)
    else break
  }
  return true
}

function captureTagGenerations(tags = []) {
  const snapshot = new Map()
  for (const tag of tags) {
    snapshot.set(tag, tagGenerations.get(tag) || 0)
  }
  return snapshot
}

function areTagGenerationsValid(snapshot) {
  for (const [tag, gen] of snapshot.entries()) {
    if ((tagGenerations.get(tag) || 0) !== gen) return false
  }
  return true
}

function notifySubscribers(key, event) {
  const subs = subscribers.get(key)
  if (!subs || subs.size === 0) return
  for (const fn of [...subs]) {
    try {
      fn(event)
    } catch {
      // 订阅回调异常不影响其他订阅者
    }
  }
}

export async function fetchCachedQuery(
  path,
  {
    params,
    ttlMs = 20_000,
    hardTtlMs,
    staleWhileRevalidate = true,
    tags = [],
    force = false,
    signal,
    skipErrorToast = false,
    extra,
  } = {}
) {
  const normalizedTags = Array.isArray(tags) ? [...new Set([...tags, path])] : [path]
  const key = buildQueryCacheKey(path, params, extra)
  const now = Date.now()
  const existing = queryCache.get(key)
  const effectiveHardTtl = hardTtlMs ?? Math.max(ttlMs * 5, 120_000)

  const revalidate = () => {
    const flight = inflightQueries.get(key)
    if (flight) return flight
    if (inflightQueries.size >= MAX_INFLIGHT) {
      return api(path, { params, signal, skipErrorToast })
    }
    const startCacheGen = cacheGeneration
    const startSessionGen = getSessionGeneration()
    const startAuthzEpoch = authorizationEpoch.value
    const startIdentity = getSessionIdentity()
    const startTagGens = captureTagGenerations(normalizedTags)

    const promise = api(path, { params, signal, skipErrorToast })
      .then((data) => {
        const stillValid =
          startCacheGen === cacheGeneration &&
          startSessionGen === getSessionGeneration() &&
          startAuthzEpoch === authorizationEpoch.value &&
          startIdentity === getSessionIdentity() &&
          Boolean(getToken() || startIdentity === 'anon') &&
          areTagGenerationsValid(startTagGens)

        if (stillValid) {
          const doneAt = Date.now()
          const entry = {
            data,
            tags: normalizedTags,
            fetchedAt: doneAt,
            expiresAt: doneAt + Math.max(0, ttlMs),
            hardExpiresAt: doneAt + Math.max(ttlMs, effectiveHardTtl),
            path,
          }
          touchEntry(key, entry)
          notifySubscribers(key, { type: 'data', data, updatedAt: doneAt })
        }
        return data
      })
      .catch((err) => {
        if (err?.name !== 'AbortError' && startCacheGen === cacheGeneration && startSessionGen === getSessionGeneration()) {
          notifySubscribers(key, { type: 'error', error: err })
        }
        throw err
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
    if (now >= existing.hardExpiresAt) {
      evictEntry(key)
    } else if (now < existing.expiresAt) {
      touchEntry(key, existing)
      return existing.data
    } else if (staleWhileRevalidate) {
      void revalidate().catch(() => {})
      return existing.data
    }
  }

  return revalidate()
}

export function createQueryObserver(
  path,
  {
    params,
    ttlMs = 20_000,
    hardTtlMs,
    staleWhileRevalidate = true,
    tags = [],
    skipErrorToast = false,
    extra,
  } = {}
) {
  const normalizedTags = Array.isArray(tags) ? [...new Set([...tags, path])] : [path]
  const data = shallowRef(null)
  const loading = ref(false)
  const refreshing = ref(false)
  const error = ref(null)
  const updatedAt = ref(0)
  const isStale = ref(false)

  let disposed = false
  let currentKey = buildQueryCacheKey(path, params, extra)
  let currentUnsub = null
  let fetchSeq = 0

  function bindKey(nextKey) {
    if (currentUnsub) currentUnsub()
    currentKey = nextKey
    if (!subscribers.has(currentKey)) subscribers.set(currentKey, new Set())
    const handler = (evt) => {
      if (disposed) return
      if (evt.type === 'data') {
        data.value = evt.data
        updatedAt.value = evt.updatedAt || Date.now()
        isStale.value = false
        error.value = null
        loading.value = false
        refreshing.value = false
      } else if (evt.type === 'error') {
        error.value = evt.error
        loading.value = false
        refreshing.value = false
      } else if (evt.type === 'invalidated') {
        isStale.value = true
      }
    }
    subscribers.get(currentKey).add(handler)
    currentUnsub = () => {
      const set = subscribers.get(currentKey)
      if (set) {
        set.delete(handler)
        if (set.size === 0) subscribers.delete(currentKey)
      }
    }
  }

  bindKey(currentKey)

  async function refetch({ force = false, paramsOverride } = {}) {
    if (disposed) return null
    const seq = ++fetchSeq
    const activeParams = paramsOverride !== undefined ? paramsOverride : params
    const key = buildQueryCacheKey(path, activeParams, extra)
    if (key !== currentKey) bindKey(key)

    const existing = queryCache.get(key)
    const now = Date.now()
    const hasUsableStale = !force && existing && now < existing.hardExpiresAt
    if (hasUsableStale) {
      data.value = existing.data
      updatedAt.value = existing.fetchedAt
      isStale.value = now >= existing.expiresAt
      if (now < existing.expiresAt) {
        error.value = null
        return existing.data
      }
      refreshing.value = true
    } else {
      loading.value = true
    }
    error.value = null

    try {
      const res = await fetchCachedQuery(path, {
        params: activeParams,
        ttlMs,
        hardTtlMs,
        staleWhileRevalidate,
        tags: normalizedTags,
        force,
        skipErrorToast,
        extra,
      })
      if (disposed || seq !== fetchSeq) return res
      data.value = res
      updatedAt.value = Date.now()
      isStale.value = false
      return res
    } catch (err) {
      if (!disposed && seq === fetchSeq) {
        error.value = err
        if (!hasUsableStale) {
          data.value = null
        }
      }
      throw err
    } finally {
      if (!disposed && seq === fetchSeq) {
        loading.value = false
        refreshing.value = false
      }
    }
  }

  function invalidate() {
    invalidateQueryTags(normalizedTags)
  }

  function unsubscribe() {
    disposed = true
    if (currentUnsub) {
      currentUnsub()
      currentUnsub = null
    }
  }

  if (typeof getCurrentInstance === 'function' && getCurrentInstance()) {
    onBeforeUnmount(unsubscribe)
  }

  return {
    data,
    loading,
    refreshing,
    error,
    updatedAt,
    isStale,
    refetch,
    invalidate,
    unsubscribe,
  }
}

export const useCachedQuery = createQueryObserver

export function invalidateQueryTags(tags) {
  const tagList = Array.isArray(tags) ? tags : [tags]
  const tagSet = new Set(tagList)
  for (const tag of tagSet) {
    tagGenerations.set(tag, (tagGenerations.get(tag) || 0) + 1)
  }
  for (const [key, entry] of queryCache.entries()) {
    if (entry.tags.some((t) => tagSet.has(t)) || tagSet.has(entry.path)) {
      evictEntry(key)
      notifySubscribers(key, { type: 'invalidated' })
    }
  }
  dispatchCacheInvalidated([...tagSet])
}

export function clearQueryCache() {
  cacheGeneration += 1
  queryCache.clear()
  inflightQueries.clear()
  totalBytes = 0
}

export function getQueryCacheStats() {
  return {
    size: queryCache.size,
    inflight: inflightQueries.size,
    totalBytes,
    cacheGeneration,
    subscribers: subscribers.size,
  }
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('nanshan-admin-session-cleared', clearQueryCache)
  window.addEventListener('nanshan-admin-session-changed', clearQueryCache)
  window.addEventListener('nanshan-admin-authz-changed', clearQueryCache)
  window.addEventListener('nanshan-admin-permissions-denied', clearQueryCache)
}
