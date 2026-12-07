 // 统一 API 客户端：同源走 vite 代理（/api → 127.0.0.1:8787）
// 响应契约：{ code: 0, message, data, requestId }；非 0 一律抛错（含错误码）

import { showToast } from '../utils/toast.js'
import { getDeviceInstanceId } from '../utils/device-instance.js'

const BASE = '/api/tech-transfer/v1'
const TOKEN_KEY = 'nanshan_admin_token'
const USER_KEY = 'nanshan_admin_user'
const REFRESH_KEY = 'nanshan_admin_refresh_token'
const AUTHZ_VER_KEY = 'nanshan_admin_authz_version'

let sessionGeneration = 1
let lastObservedToken = typeof localStorage !== 'undefined' ? (localStorage.getItem(TOKEN_KEY) || '') : ''
let currentSessionIdentity = ''

function hashIdentityFallback(str) {
  let h = 2166136261
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return (h >>> 0).toString(36)
}

export function computeSessionIdentity(user, token) {
  if (user && (user.id != null || user.userId != null || user.userNo)) {
    return `u:${user.id ?? user.userId ?? user.userNo}`
  }
  if (token) {
    return `t:${hashIdentityFallback(String(token))}`
  }
  return ''
}

function dispatchSessionEvent(name, detail) {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    const evt = typeof CustomEvent === 'function' ? new CustomEvent(name, { detail }) : new Event(name)
    window.dispatchEvent(evt)
  }
}

function syncSessionStateFromStorage() {
  if (typeof localStorage === 'undefined') return
  const token = localStorage.getItem(TOKEN_KEY) || ''
  let user = null
  try {
    user = JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    user = null
  }
  const nextIdentity = computeSessionIdentity(user, token)
  if (!token && lastObservedToken) {
    lastObservedToken = ''
    currentSessionIdentity = ''
    sessionGeneration += 1
    inflightGets.clear()
    refreshFlight = null
    dispatchSessionEvent('nanshan-admin-session-cleared', { sessionGeneration })
    return
  }
  if (token && nextIdentity !== currentSessionIdentity) {
    lastObservedToken = token
    currentSessionIdentity = nextIdentity
    sessionGeneration += 1
    inflightGets.clear()
    refreshFlight = null
    dispatchSessionEvent('nanshan-admin-session-changed', {
      sessionGeneration,
      sessionIdentity: currentSessionIdentity,
    })
    return
  }
  lastObservedToken = token
  currentSessionIdentity = nextIdentity
}

if (typeof localStorage !== 'undefined') {
  try {
    const initUser = JSON.parse(localStorage.getItem(USER_KEY) || 'null')
    currentSessionIdentity = computeSessionIdentity(initUser, lastObservedToken)
  } catch {
    currentSessionIdentity = computeSessionIdentity(null, lastObservedToken)
  }
}

export function getSessionGeneration() {
  syncSessionStateFromStorage()
  return sessionGeneration
}

export function getSessionIdentity() {
  syncSessionStateFromStorage()
  return currentSessionIdentity
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY) || ''
}

export function getSavedUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    return null
  }
}

export function saveSession(token, user, refreshToken, { isTokenRotation = false } = {}) {
  const prevIdentity = currentSessionIdentity
  const nextToken = token || ''
  const nextIdentity = computeSessionIdentity(user, nextToken)

  localStorage.setItem(TOKEN_KEY, nextToken)
  localStorage.setItem(USER_KEY, JSON.stringify(user || {}))
  if (refreshToken) {
    localStorage.setItem(REFRESH_KEY, refreshToken)
  } else {
    localStorage.removeItem(REFRESH_KEY)
  }

  lastObservedToken = nextToken
  currentSessionIdentity = nextIdentity

  if (isTokenRotation) {
    dispatchSessionEvent('nanshan-admin-token-rotated', {
      sessionGeneration,
      sessionIdentity: currentSessionIdentity,
    })
    return
  }

  if (!prevIdentity || prevIdentity !== nextIdentity) {
    sessionGeneration += 1
    inflightGets.clear()
    refreshFlight = null
    dispatchSessionEvent('nanshan-admin-session-changed', {
      sessionGeneration,
      sessionIdentity: currentSessionIdentity,
    })
  }
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
  localStorage.removeItem(REFRESH_KEY)
  localStorage.removeItem(AUTHZ_VER_KEY)
  lastObservedToken = ''
  currentSessionIdentity = ''
  sessionGeneration += 1
  inflightGets.clear()
  refreshFlight = null
  dispatchSessionEvent('nanshan-admin-session-cleared', { sessionGeneration })
}

let refreshFlight = null

// 用 refreshToken 换新的 access/refresh token（按会话代次隔离 single-flight）
async function refreshAccessToken() {
  syncSessionStateFromStorage()
  const startGen = sessionGeneration
  const startIdentity = currentSessionIdentity
  const startRefreshToken = getRefreshToken()
  if (!startRefreshToken || !getToken()) {
    return { ok: false, stale: false, accessToken: null }
  }
  if (
    refreshFlight &&
    refreshFlight.sessionGeneration === startGen &&
    refreshFlight.refreshToken === startRefreshToken
  ) {
    return refreshFlight.promise
  }

  const promise = (async () => {
    try {
      const resp = await fetch(`${BASE}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refreshToken: startRefreshToken })
      })
      const payload = await resp.json().catch(() => ({}))
      if (!resp.ok || payload.code !== 0 || !payload?.data?.accessToken) {
        return { ok: false, stale: sessionGeneration !== startGen, accessToken: null }
      }
      // 双重校验：写入 localStorage 前验证会话代次、身份与 refreshToken 未发生切换或注销
      syncSessionStateFromStorage()
      if (
        sessionGeneration !== startGen ||
        currentSessionIdentity !== startIdentity ||
        getRefreshToken() !== startRefreshToken ||
        !getToken()
      ) {
        return { ok: false, stale: true, accessToken: null }
      }
      const nextAccess = payload.data.accessToken
      const nextRefresh = payload.data.refreshToken || startRefreshToken
      localStorage.setItem(TOKEN_KEY, nextAccess)
      localStorage.setItem(REFRESH_KEY, nextRefresh)
      lastObservedToken = nextAccess
      const savedUser = getSavedUser()
      currentSessionIdentity = computeSessionIdentity(savedUser, nextAccess)
      dispatchSessionEvent('nanshan-admin-token-rotated', {
        sessionGeneration,
        sessionIdentity: currentSessionIdentity,
      })
      return { ok: true, stale: false, accessToken: nextAccess }
    } catch {
      return { ok: false, stale: sessionGeneration !== startGen, accessToken: null }
    }
  })()

  const flightRecord = {
    sessionGeneration: startGen,
    sessionIdentity: startIdentity,
    refreshToken: startRefreshToken,
    promise,
  }
  refreshFlight = flightRecord
  try {
    return await promise
  } finally {
    if (refreshFlight === flightRecord) {
      refreshFlight = null
    }
  }
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('storage', (event) => {
    if (
      event.key &&
      event.key !== TOKEN_KEY &&
      event.key !== USER_KEY &&
      event.key !== REFRESH_KEY
    ) {
      return
    }
    const prevToken = lastObservedToken
    const prevIdentity = currentSessionIdentity
    syncSessionStateFromStorage()
    if (prevToken && lastObservedToken && prevToken !== lastObservedToken && prevIdentity === currentSessionIdentity) {
      dispatchSessionEvent('nanshan-admin-token-rotated', {
        sessionGeneration,
        sessionIdentity: currentSessionIdentity,
      })
    }
  })
}

// 按状态码映射友好的中文提示，避免在每个调用方重复翻译。
function friendlyMessageForStatus(status, error) {
  if (error && error.code === 'NETWORK_ERROR') return '网络连接失败'
  if (status === 401) return '登录已过期'
  if (status === 403) return '无权限执行此操作'
  if (status === 404) return '资源不存在'
  if (status === 409) return '操作冲突，请刷新重试'
  if (status === 429) return '操作过于频繁，请稍后再试'
  if (status === 500 || status === 502 || status === 503) return '服务暂时不可用，请稍后重试'
  return ''
}

// 集中错误 toast：仅对未取消的请求弹一次友好提示；调用方仍可 catch 做局部展示。
let lastToastMessage = ''
let lastToastAt = 0
function notifyError(error) {
  if (!error) return
  if (
    error.name === 'AbortError' ||
    error.name === 'TimeoutError' ||
    error.name === 'StaleQueryError' ||
    error.code === 'STALE_QUERY' ||
    error.code === 'STALE_SESSION'
  ) {
    return
  }
  const message = friendlyMessageForStatus(error.status, error)
  if (!message) return
  const now = Date.now()
  if (message === lastToastMessage && now - lastToastAt < 1500) return
  lastToastMessage = message
  lastToastAt = now
  showToast(message)
}

// GET 请求去重：同 URL 的在途 GET 共享同一个 promise，避免并发重复请求。
const inflightGets = new Map()

function buildUrl(path, params) {
  const url = new URL(BASE + path, window.location.origin)
  if (params) {
    Object.entries(params)
      .sort(([a], [b]) => a.localeCompare(b))
      .forEach(([k, v]) => {
        if (v !== '' && v !== null && v !== undefined) {
          url.searchParams.set(k, v)
        }
      })
  }
  return url
}

export async function api(path, {
  method = 'GET',
  body,
  params,
  headers: extraHeaders,
  skipAuthRefresh,
  signal,
  guestOn401 = false,
  skipErrorToast = false,
} = {}) {
  const url = buildUrl(path, params)

  const isGet = method.toUpperCase() === 'GET'

  // GET 去重：同 URL 在途请求共享一次。
  // 仅对未传 signal 的 GET 去重，避免与 useAbortable 的取消语义冲突
  // （带 signal 的调用自行管理生命周期，不参与共享）。
  if (isGet && !signal) {
    const reqGen = getSessionGeneration()
    const cacheKey = JSON.stringify([reqGen, getSessionIdentity(), url.pathname, url.search])
    const existing = inflightGets.get(cacheKey)
    if (existing) {
      return existing
    }
    const promise = doRequest(url, { method, body, extraHeaders, skipAuthRefresh, signal, guestOn401, skipErrorToast, isGet })
      .finally(() => {
        if (inflightGets.get(cacheKey) === promise) {
          inflightGets.delete(cacheKey)
        }
      })
    inflightGets.set(cacheKey, promise)
    return promise
  }

  return doRequest(url, { method, body, extraHeaders, skipAuthRefresh, signal, guestOn401, skipErrorToast, isGet })
}

async function doRequest(url, { method, body, extraHeaders, skipAuthRefresh, signal, guestOn401, skipErrorToast, isGet }) {
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData
  const reqSessionGen = getSessionGeneration()
  const buildHeaders = () => {
    const headers = {}
    if (extraHeaders && typeof extraHeaders === 'object') {
      for (const [k, v] of Object.entries(extraHeaders)) {
        if (v !== undefined && v !== null && v !== '') {
          headers[k] = String(v)
        }
      }
    }
    if (/\/auth\/recovery\/start$|\/me\/security\/contact\/challenge$|\/me\/security\/step-up\/challenge$/.test(url.pathname)) {
      headers['X-Client-Source'] = 'h5'
      const deviceId = getDeviceInstanceId()
      if (deviceId) headers['X-Device-Id'] = deviceId
    }
    if (!isForm) headers['Content-Type'] = 'application/json'
    const token = getToken()
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }
    return headers
  }

  const request = (headers, attemptSignal) =>
    fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : (isForm ? body : JSON.stringify(body)),
      signal: attemptSignal || signal,
    })

  let resp
  try {
    resp = await request(buildHeaders())
  } catch (err) {
    if (err && (err.name === 'AbortError' || err.name === 'TimeoutError')) throw err
    // 网络失败：GET 重试一次（非取消/超时），其余直接抛。
    if (isGet && !signal?.aborted) {
      try {
        resp = await request(buildHeaders())
      } catch (retryErr) {
        if (retryErr && (retryErr.name === 'AbortError' || retryErr.name === 'TimeoutError')) throw retryErr
        const error = new Error('网络连接失败')
        error.code = 'NETWORK_ERROR'
        error.status = 0
        if (!skipErrorToast) notifyError(error)
        throw error
      }
    } else {
      const error = new Error('网络连接失败')
      error.code = 'NETWORK_ERROR'
      error.status = 0
      if (!skipErrorToast) notifyError(error)
      throw error
    }
  }

  // access token 过期：静默续期一次并重放原请求
  if (resp.status === 401 && !skipAuthRefresh && getToken()) {
    if (reqSessionGen !== getSessionGeneration()) {
      const staleErr = new Error('会话已切换')
      staleErr.status = 401
      staleErr.code = 'STALE_SESSION'
      throw staleErr
    }
    const refreshResult = await refreshAccessToken()
    if (refreshResult?.ok) {
      if (signal?.aborted) {
        const abortErr = new Error('The operation was aborted.')
        abortErr.name = 'AbortError'
        throw abortErr
      }
      if (reqSessionGen !== getSessionGeneration()) {
        const staleErr = new Error('会话已切换')
        staleErr.status = 401
        staleErr.code = 'STALE_SESSION'
        throw staleErr
      }
      resp = await request(buildHeaders())
    } else if (refreshResult?.stale || reqSessionGen !== getSessionGeneration()) {
      // 旧会话的 401 不得清除新会话
      const staleErr = new Error('会话已切换')
      staleErr.status = 401
      staleErr.code = 'STALE_SESSION'
      throw staleErr
    } else {
      // 会话彻底失效（refresh 也无效/缺失）
      if (guestOn401) {
        // 公共列表/详情页：静默降级为游客视图，不强制跳登录。
        return null
      }
      clearSession()
      if (typeof window !== 'undefined' && window.location?.pathname && !window.location.pathname.startsWith('/login') && typeof window.location.assign === 'function') {
        window.location.assign('/login')
      }
    }
  }

  const payload = await resp.json().catch(error => {
    if (error?.name === 'AbortError') throw error
    return {}
  })
  if (!resp.ok || payload.code !== 0) {
    if (resp.status === 403 && url.pathname.startsWith(`${BASE}/admin/`) && !url.pathname.endsWith('/me/permissions')) {
      window.dispatchEvent(new Event('nanshan-admin-permissions-denied'))
    }
    let msg = payload.message || `请求失败（${resp.status}）`
    if (typeof payload.details === 'string' && payload.details.trim()) {
      msg = payload.details.trim()
    } else if (Array.isArray(payload.details) && payload.details.length > 0) {
      const first = payload.details[0]
      if (typeof first === 'string' && first.trim()) {
        msg = first.trim()
      } else if (first && typeof first.message === 'string' && first.message.trim()) {
        msg = first.message.trim()
      }
    }
    const error = new Error(msg)
    error.code = payload.code
    error.status = resp.status
    error.details = payload.details
    error.requestId = payload.requestId
    const retryHeader = resp.headers.get('Retry-After')
    const parsedRetry = retryHeader ? Number.parseInt(retryHeader, 10) : Number(payload?.details?.retryAfter || 0)
    if (Number.isFinite(parsedRetry) && parsedRetry > 0) {
      error.retryAfter = parsedRetry
    }
    if (!skipErrorToast) notifyError(error)
    throw error
  }
  return payload.data
}
