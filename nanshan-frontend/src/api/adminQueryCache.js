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
let nextFlightId = 0
let totalBytes = 0

export class StaleQueryError extends Error {
  constructor(message = '查询结果已过期') {
    super(message)
    this.name = 'StaleQueryError'
    this.code = 'STALE_QUERY'
    this.isStaleQuery = true
  }
}

export function isStaleQueryError(err) {
  return Boolean(err && (err.isStaleQuery || err.code === 'STALE_QUERY' || err.name === 'StaleQueryError'))
}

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

function captureValidityMeta(tags) {
  return {
    startCacheGen: cacheGeneration,
    startSessionGen: getSessionGeneration(),
    startAuthzEpoch: authorizationEpoch.value,
    startIdentity: getSessionIdentity() || 'anon',
    startTagGens: captureTagGenerations(tags),
  }
}

function isFlightStillValid(meta) {
  if (!meta) return false
  const currentIdentity = getSessionIdentity() || 'anon'
  return (
    meta.startCacheGen === cacheGeneration &&
    meta.startSessionGen === getSessionGeneration() &&
    meta.startAuthzEpoch === authorizationEpoch.value &&
    meta.startIdentity === currentIdentity &&
    Boolean(getToken() || meta.startIdentity === 'anon') &&
    areTagGenerationsValid(meta.startTagGens)
  )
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

function notifyAllSubscribers(event) {
  for (const subs of subscribers.values()) {
    for (const fn of [...subs]) {
      try {
        fn(event)
      } catch {
        // ignore subscriber errors
      }
    }
  }
}

function makeAbortError() {
  const err = new Error('The operation was aborted.')
  err.name = 'AbortError'
  return err
}

function attachConsumerSignal(flight, consumerSignal) {
  flight.consumers += 1
  let released = false
  const release = () => {
    if (released) return
    released = true
    flight.consumers = Math.max(0, flight.consumers - 1)
    if (flight.consumers === 0) {
      flight.aborted = true
      if (inflightQueries.get(flight.key) === flight) {
        inflightQueries.delete(flight.key)
      }
      if (flight.abortController) {
        flight.abortController.abort()
      }
    }
  }

  if (!consumerSignal) {
    return flight.promise.finally(release)
  }
  if (consumerSignal.aborted) {
    release()
    return Promise.reject(makeAbortError())
  }

  return new Promise((resolve, reject) => {
    const onAbort = () => {
      cleanup()
      release()
      reject(makeAbortError())
    }
    const cleanup = () => {
      consumerSignal.removeEventListener('abort', onAbort)
    }
    consumerSignal.addEventListener('abort', onAbort, { once: true })
    flight.promise.then(
      (res) => {
        cleanup()
        release()
        resolve(res)
      },
      (err) => {
        cleanup()
        release()
        reject(err)
      }
    )
  })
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
    if (signal?.aborted) {
      return Promise.reject(makeAbortError())
    }
    const existingFlight = inflightQueries.get(key)
    if (existingFlight) {
      if (
        !existingFlight.aborted &&
        !existingFlight.abortController?.signal?.aborted &&
        isFlightStillValid(existingFlight.meta)
      ) {
        return attachConsumerSignal(existingFlight, signal)
      }
      inflightQueries.delete(key)
    }

    const meta = captureValidityMeta(normalizedTags)
    if (inflightQueries.size >= MAX_INFLIGHT) {
      return api(path, { params, signal, skipErrorToast, dedupe: false }).then(
        (data) => {
          if (!isFlightStillValid(meta)) {
            throw new StaleQueryError('exceeded max inflight and invalidated')
          }
          return data
        },
        (err) => {
          if (!isFlightStillValid(meta)) {
            throw new StaleQueryError('exceeded max inflight error invalidated')
          }
          throw err
        }
      )
    }

    const flightId = ++nextFlightId
    const ac = typeof AbortController === 'function' ? new AbortController() : null
    const flightRecord = {
      flightId,
      key,
      tags: normalizedTags,
      path,
      meta,
      consumers: 0,
      aborted: false,
      abortController: ac,
      promise: null,
    }

    const promise = api(path, { params, signal: ac?.signal, skipErrorToast, dedupe: false })
      .then((data) => {
        if (!isFlightStillValid(meta)) {
          throw new StaleQueryError('query invalidated before completion')
        }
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
        return data
      })
      .catch((err) => {
        if (err?.name !== 'AbortError' && !isStaleQueryError(err) && isFlightStillValid(meta)) {
          notifySubscribers(key, { type: 'error', error: err })
        }
        throw err
      })
      .finally(() => {
        const cur = inflightQueries.get(key)
        if (cur && cur.flightId === flightId) {
          inflightQueries.delete(key)
        }
      })

    flightRecord.promise = promise
    inflightQueries.set(key, flightRecord)
    return attachConsumerSignal(flightRecord, signal)
  }

  if (!force && existing) {
    const cacheMeta = captureValidityMeta(normalizedTags)
    if (now >= existing.hardExpiresAt) {
      evictEntry(key)
    } else if (now < existing.expiresAt) {
      if (!isFlightStillValid(cacheMeta)) {
        throw new StaleQueryError('cache hit invalidated by session/authz change')
      }
      touchEntry(key, existing)
      return existing.data
    } else if (staleWhileRevalidate) {
      if (!isFlightStillValid(cacheMeta)) {
        throw new StaleQueryError('swr cache hit invalidated by session/authz change')
      }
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
      if (evt.type === 'reset') {
        fetchSeq += 1
        data.value = null
        error.value = null
        loading.value = false
        refreshing.value = false
        updatedAt.value = 0
        isStale.value = true
      } else if (evt.type === 'data') {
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

    const validitySnap = captureValidityMeta(normalizedTags)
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
      if (disposed || seq !== fetchSeq || !isFlightStillValid(validitySnap)) {
        return null
      }
      data.value = res
      updatedAt.value = Date.now()
      isStale.value = false
      return res
    } catch (err) {
      if (isStaleQueryError(err) || err?.name === 'AbortError') {
        return null
      }
      if (!disposed && seq === fetchSeq && isFlightStillValid(validitySnap)) {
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
    fetchSeq += 1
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
  // 隔离匹配的在途请求，避免后续请求加入已失效的 Promise
  for (const [key, flight] of inflightQueries.entries()) {
    if (flight.tags.some((t) => tagSet.has(t)) || tagSet.has(flight.path)) {
      inflightQueries.delete(key)
    }
  }
  dispatchCacheInvalidated([...tagSet])
}

export function clearQueryCache({ resetObservers = false } = {}) {
  cacheGeneration += 1
  queryCache.clear()
  inflightQueries.clear()
  totalBytes = 0
  if (resetObservers) {
    notifyAllSubscribers({ type: 'reset' })
  }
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
  const resetCacheAndObservers = () => clearQueryCache({ resetObservers: true })
  window.addEventListener('nanshan-admin-session-cleared', resetCacheAndObservers)
  window.addEventListener('nanshan-admin-session-changed', resetCacheAndObservers)
  window.addEventListener('nanshan-admin-authz-changed', resetCacheAndObservers)
  window.addEventListener('nanshan-admin-permissions-denied', resetCacheAndObservers)
}
