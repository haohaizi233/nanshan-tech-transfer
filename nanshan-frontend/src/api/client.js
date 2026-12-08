 // 统一 API 客户端：同源走 vite 代理（/api → 127.0.0.1:8787）
// 响应契约：{ code: 0, message, data, requestId }；非 0 一律抛错（含错误码）

import { showToast } from '../utils/toast.js'
import { getDeviceInstanceId } from '../utils/device-instance.js'

const BASE = '/api/tech-transfer/v1'
const TOKEN_KEY = 'nanshan_admin_token'
const USER_KEY = 'nanshan_admin_user'
const REFRESH_KEY = 'nanshan_admin_refresh_token'
const AUTHZ_VER_KEY = 'nanshan_admin_authz_version'
const LOGIN_SESSION_KEY = 'nanshan_admin_login_session_id'
const CRED_REV_KEY = 'nanshan_admin_cred_rev'
const SESSION_RECORD_KEY = 'nanshan_admin_session_record'
const LOGOUT_TOMBSTONE_KEY = 'nanshan_admin_session_logged_out'

let sessionGeneration = 1
let lastObservedToken = typeof localStorage !== 'undefined' ? (localStorage.getItem(TOKEN_KEY) || '') : ''
let lastObservedUserIdentity = ''
let currentLoginSessionId = typeof localStorage !== 'undefined' ? (localStorage.getItem(LOGIN_SESSION_KEY) || '') : ''
let lastObservedCredRev = typeof localStorage !== 'undefined' ? Number(localStorage.getItem(CRED_REV_KEY) || 0) : 0
let currentSessionIdentity = ''
let cachedSessionRaw = null
let cachedSessionRecord = null

const sessionChannel =
  typeof BroadcastChannel === 'function' ? new BroadcastChannel('nanshan_admin_session') : null
if (sessionChannel && typeof sessionChannel.unref === 'function') {
  sessionChannel.unref()
}

function readAtomicSessionRecord() {
  if (typeof localStorage === 'undefined') return null
  const raw = localStorage.getItem(SESSION_RECORD_KEY)
  const legacyToken = localStorage.getItem(TOKEN_KEY) || ''
  if (!raw && localStorage.getItem(LOGOUT_TOMBSTONE_KEY) === '1') {
    cachedSessionRaw = null
    cachedSessionRecord = null
    return null
  }
  if (raw) {
    if (raw === cachedSessionRaw && cachedSessionRecord) {
      if (!legacyToken && cachedSessionRecord.accessToken) return null
      if (!legacyToken || !cachedSessionRecord.accessToken || legacyToken === cachedSessionRecord.accessToken) {
        return cachedSessionRecord
      }
    }
    try {
      const parsed = JSON.parse(raw)
      if (parsed && typeof parsed === 'object') {
        if (!legacyToken && parsed.accessToken) return null
        if (legacyToken && parsed.accessToken && legacyToken !== parsed.accessToken) {
          // fall through to legacy reconstruction
        } else {
          cachedSessionRaw = raw
          cachedSessionRecord = parsed
          return parsed
        }
      }
    } catch {
      // ignore malformed JSON
    }
  }
  if (!legacyToken) return null
  let user = null
  try {
    user = JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    user = null
  }
  return {
    version: 1,
    userIdentity: computeUserIdentity(user),
    loginSessionId: localStorage.getItem(LOGIN_SESSION_KEY) || '',
    credentialRevision: Number(localStorage.getItem(CRED_REV_KEY) || 1),
    accessToken: legacyToken,
    refreshToken: localStorage.getItem(REFRESH_KEY) || '',
    user: user || {},
    authzVersion: localStorage.getItem(AUTHZ_VER_KEY) || '',
    updatedAt: Date.now(),
  }
}

function writeAtomicSessionRecord(record) {
  if (typeof localStorage === 'undefined') return
  const payload = {
    version: 1,
    userIdentity: record.userIdentity || '',
    loginSessionId: record.loginSessionId || '',
    credentialRevision: Number(record.credentialRevision || 1),
    accessToken: record.accessToken || '',
    refreshToken: record.refreshToken || '',
    user: record.user || {},
    authzVersion: record.authzVersion ?? (localStorage.getItem(AUTHZ_VER_KEY) || ''),
    updatedAt: Date.now(),
  }
  const serialized = JSON.stringify(payload)
  cachedSessionRaw = serialized
  cachedSessionRecord = payload
  localStorage.removeItem(LOGOUT_TOMBSTONE_KEY)
  localStorage.setItem(SESSION_RECORD_KEY, serialized)
  localStorage.setItem(TOKEN_KEY, payload.accessToken)
  localStorage.setItem(USER_KEY, JSON.stringify(payload.user))
  if (payload.refreshToken) {
    localStorage.setItem(REFRESH_KEY, payload.refreshToken)
  } else {
    localStorage.removeItem(REFRESH_KEY)
  }
  if (payload.loginSessionId) {
    localStorage.setItem(LOGIN_SESSION_KEY, payload.loginSessionId)
  } else {
    localStorage.removeItem(LOGIN_SESSION_KEY)
  }
  localStorage.setItem(CRED_REV_KEY, String(payload.credentialRevision))
}

function broadcastSessionMessage(type, detail = {}) {
  try {
    sessionChannel?.postMessage({ type, ...detail })
  } catch {
    // ignore closed channel
  }
}

function hashIdentityFallback(str) {
  let h = 2166136261
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return (h >>> 0).toString(36)
}

function generateLoginSessionId() {
  const rand = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID().slice(0, 12)
    : Math.random().toString(36).slice(2, 10)
  return `ls_${Date.now().toString(36)}_${rand}`
}

export function computeUserIdentity(user) {
  if (user && (user.id != null || user.userId != null || user.userNo)) {
    return `u:${user.id ?? user.userId ?? user.userNo}`
  }
  return ''
}

export function computeSessionIdentity(user, token, loginSessionId = '') {
  if (loginSessionId) return loginSessionId
  const userId = computeUserIdentity(user)
  if (userId) return userId
  if (token) {
    return `t:${hashIdentityFallback(String(token))}`
  }
  return ''
}

export function getUserIdentity() {
  syncSessionStateFromStorage()
  return lastObservedUserIdentity
}

export function getLoginSessionIdentity() {
  syncSessionStateFromStorage()
  return currentLoginSessionId
}

export function getCredentialRevision() {
  if (typeof localStorage === 'undefined') return lastObservedCredRev
  return Number(localStorage.getItem(CRED_REV_KEY) || 0)
}

function dispatchSessionEvent(name, detail) {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    const evt = typeof CustomEvent === 'function' ? new CustomEvent(name, { detail }) : new Event(name)
    window.dispatchEvent(evt)
  }
}

function syncSessionStateFromStorage() {
  if (typeof localStorage === 'undefined') return
  const rec = readAtomicSessionRecord()
  const token = rec?.accessToken || ''
  const user = rec?.user || null
  const storedLoginId = rec?.loginSessionId || ''
  const storedCredRev = Number(rec?.credentialRevision || 0)
  const nextUserId = rec?.userIdentity || computeUserIdentity(user)
  const nextIdentity = computeSessionIdentity(user, token, storedLoginId)

  if (!token && (lastObservedToken || currentLoginSessionId || currentSessionIdentity)) {
    lastObservedToken = ''
    lastObservedUserIdentity = ''
    currentLoginSessionId = ''
    lastObservedCredRev = 0
    currentSessionIdentity = ''
    sessionGeneration += 1
    inflightGets.clear()
    refreshFlight = null
    dispatchSessionEvent('nanshan-admin-session-cleared', { sessionGeneration })
    return
  }

  const loginChanged = Boolean(storedLoginId && currentLoginSessionId && storedLoginId !== currentLoginSessionId)
  const identityChanged = Boolean(token && (loginChanged || nextIdentity !== currentSessionIdentity || (nextUserId && lastObservedUserIdentity && nextUserId !== lastObservedUserIdentity)))

  if (identityChanged) {
    lastObservedToken = token
    lastObservedUserIdentity = nextUserId
    currentLoginSessionId = storedLoginId
    lastObservedCredRev = storedCredRev
    currentSessionIdentity = nextIdentity
    sessionGeneration += 1
    inflightGets.clear()
    refreshFlight = null
    dispatchSessionEvent('nanshan-admin-session-changed', {
      sessionGeneration,
      sessionIdentity: currentSessionIdentity,
      loginSessionId: currentLoginSessionId,
    })
    return
  }

  const rotated = Boolean(
    token &&
    lastObservedToken &&
    (token !== lastObservedToken || storedCredRev > lastObservedCredRev)
  )
  lastObservedToken = token
  lastObservedUserIdentity = nextUserId
  if (storedLoginId) currentLoginSessionId = storedLoginId
  lastObservedCredRev = storedCredRev
  currentSessionIdentity = nextIdentity
  if (rotated) {
    dispatchSessionEvent('nanshan-admin-token-rotated', {
      sessionGeneration,
      sessionIdentity: currentSessionIdentity,
      credentialRevision: storedCredRev,
    })
  }
}

if (typeof localStorage !== 'undefined') {
  try {
    const initUser = JSON.parse(localStorage.getItem(USER_KEY) || 'null')
    lastObservedUserIdentity = computeUserIdentity(initUser)
    if (lastObservedToken && !currentLoginSessionId) {
      currentLoginSessionId = generateLoginSessionId()
      localStorage.setItem(LOGIN_SESSION_KEY, currentLoginSessionId)
    }
    currentSessionIdentity = computeSessionIdentity(initUser, lastObservedToken, currentLoginSessionId)
  } catch {
    currentSessionIdentity = computeSessionIdentity(null, lastObservedToken, currentLoginSessionId)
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
  const rec = readAtomicSessionRecord()
  return rec?.accessToken || ''
}

export function getRefreshToken() {
  const rec = readAtomicSessionRecord()
  return rec?.refreshToken || ''
}

export function getSavedUser() {
  const rec = readAtomicSessionRecord()
  if (rec?.user) return rec.user
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    return null
  }
}

export function saveSession(token, user, refreshToken, { isTokenRotation = false, loginSessionId } = {}) {
  const nextToken = token || ''
  const nextUserId = computeUserIdentity(user)

  if (isTokenRotation) {
    const prevRec = readAtomicSessionRecord()
    const activeLoginId = currentLoginSessionId || prevRec?.loginSessionId || localStorage.getItem(LOGIN_SESSION_KEY) || generateLoginSessionId()
    const nextRev = Math.max(getCredentialRevision(), Number(prevRec?.credentialRevision || 0)) + 1
    writeAtomicSessionRecord({
      userIdentity: nextUserId,
      loginSessionId: activeLoginId,
      credentialRevision: nextRev,
      accessToken: nextToken,
      refreshToken: refreshToken || '',
      user: user || {},
    })
    lastObservedToken = nextToken
    lastObservedUserIdentity = nextUserId
    currentLoginSessionId = activeLoginId
    lastObservedCredRev = nextRev
    currentSessionIdentity = computeSessionIdentity(user, nextToken, activeLoginId)
    dispatchSessionEvent('nanshan-admin-token-rotated', {
      sessionGeneration,
      sessionIdentity: currentSessionIdentity,
      credentialRevision: nextRev,
    })
    broadcastSessionMessage('session-rotated', {
      loginSessionId: activeLoginId,
      credentialRevision: nextRev,
    })
    return
  }

  // 每一次真实登录（包括同一账号退出后重新登录或切换登录）都创建全新的 loginSessionIdentity
  const nextLoginId = loginSessionId || (nextToken ? generateLoginSessionId() : '')
  writeAtomicSessionRecord({
    userIdentity: nextUserId,
    loginSessionId: nextLoginId,
    credentialRevision: 1,
    accessToken: nextToken,
    refreshToken: refreshToken || '',
    user: user || {},
  })

  const nextIdentity = computeSessionIdentity(user, nextToken, nextLoginId)
  lastObservedToken = nextToken
  lastObservedUserIdentity = nextUserId
  currentLoginSessionId = nextLoginId
  lastObservedCredRev = 1
  currentSessionIdentity = nextIdentity

  sessionGeneration += 1
  inflightGets.clear()
  refreshFlight = null
  dispatchSessionEvent('nanshan-admin-session-changed', {
    sessionGeneration,
    sessionIdentity: currentSessionIdentity,
    loginSessionId: currentLoginSessionId,
  })
  broadcastSessionMessage('session-changed', {
    loginSessionId: currentLoginIdSafe(),
    credentialRevision: 1,
  })
}

function currentLoginIdSafe() {
  return currentLoginSessionId || ''
}

export function clearSession(expectedLoginSessionId) {
  syncSessionStateFromStorage()
  if (expectedLoginSessionId && currentLoginSessionId && expectedLoginSessionId !== currentLoginSessionId) {
    return false
  }
  cachedSessionRaw = null
  cachedSessionRecord = null
  localStorage.setItem(LOGOUT_TOMBSTONE_KEY, '1')
  localStorage.removeItem(SESSION_RECORD_KEY)
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
  localStorage.removeItem(REFRESH_KEY)
  localStorage.removeItem(AUTHZ_VER_KEY)
  localStorage.removeItem(LOGIN_SESSION_KEY)
  localStorage.removeItem(CRED_REV_KEY)
  lastObservedToken = ''
  lastObservedUserIdentity = ''
  currentLoginSessionId = ''
  lastObservedCredRev = 0
  currentSessionIdentity = ''
  sessionGeneration += 1
  inflightGets.clear()
  refreshFlight = null
  dispatchSessionEvent('nanshan-admin-session-cleared', { sessionGeneration })
  broadcastSessionMessage('session-cleared', { sessionGeneration })
  return true
}

export async function clearSessionIfCurrent(expectedLoginSessionId, expectedCredentialRevision) {
  const executeClear = () => {
    syncSessionStateFromStorage()
    const rec = readAtomicSessionRecord()
    const liveLoginId = rec?.loginSessionId || currentLoginSessionId || ''
    const liveCredRev = Number(rec?.credentialRevision ?? getCredentialRevision())
    if (expectedLoginSessionId && liveLoginId && expectedLoginSessionId !== liveLoginId) {
      return { cleared: false, reason: 'session_changed' }
    }
    if (expectedCredentialRevision != null && liveCredRev > expectedCredentialRevision) {
      return { cleared: false, reason: 'credential_rotated' }
    }
    const cleared = clearSession(expectedLoginSessionId)
    return { cleared, reason: cleared ? 'cleared' : 'session_changed' }
  }
  if (typeof navigator !== 'undefined' && navigator.locks && typeof navigator.locks.request === 'function') {
    return navigator.locks.request('nanshan_admin_auth_refresh', executeClear)
  }
  return executeClear()
}

let refreshFlight = null

function checkSiblingTabRotated(startLoginSessionId, startRefreshToken, startCredRev) {
  syncSessionStateFromStorage()
  const liveToken = getToken()
  const liveRefresh = getRefreshToken()
  const liveCredRev = getCredentialRevision()
  if (
    liveToken &&
    currentLoginSessionId === startLoginSessionId &&
    (liveRefresh !== startRefreshToken || liveCredRev > startCredRev)
  ) {
    return liveToken
  }
  return null
}

// 用 refreshToken 换新的 access/refresh token（按登录会话隔离 single-flight，支持跨 Tab 刷新竞态恢复）
async function refreshAccessToken() {
  syncSessionStateFromStorage()
  const startGen = sessionGeneration
  const startLoginSessionId = currentLoginSessionId
  const startIdentity = currentSessionIdentity
  const startRefreshToken = getRefreshToken()
  const startCredRev = getCredentialRevision()
  if (!startRefreshToken || !getToken()) {
    return { ok: false, stale: false, accessToken: null }
  }
  if (
    refreshFlight &&
    refreshFlight.sessionGeneration === startGen &&
    refreshFlight.loginSessionId === startLoginSessionId &&
    refreshFlight.refreshToken === startRefreshToken
  ) {
    return refreshFlight.promise
  }

  const runLockedRefresh = async () => {
    const executeRefresh = async () => {
      // 在锁内再次检查：若其他 Tab 已完成轮转，直接采纳新凭证，不再重复调用 /auth/refresh
      const preAdopted = checkSiblingTabRotated(startLoginSessionId, startRefreshToken, startCredRev)
      if (preAdopted) {
        return { ok: true, stale: false, adoptedFromSiblingTab: true, accessToken: preAdopted }
      }
      syncSessionStateFromStorage()
      if (
        sessionGeneration !== startGen ||
        currentLoginSessionId !== startLoginSessionId ||
        !getToken()
      ) {
        return { ok: false, stale: true, accessToken: null }
      }

      try {
        const resp = await fetch(`${BASE}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refreshToken: startRefreshToken })
        })
        const payload = await resp.json().catch(() => ({}))
        if (!resp.ok || payload.code !== 0 || !payload?.data?.accessToken) {
          const adoptedToken = checkSiblingTabRotated(startLoginSessionId, startRefreshToken, startCredRev)
          if (adoptedToken) {
            return { ok: true, stale: false, adoptedFromSiblingTab: true, accessToken: adoptedToken }
          }
          syncSessionStateFromStorage()
          const isStale = sessionGeneration !== startGen || currentLoginSessionId !== startLoginSessionId
          const isTransient = resp.status >= 500 || resp.status === 429 || resp.status === 408
          return { ok: false, stale: isStale, transient: isTransient, accessToken: null }
        }
        // 双重校验：写入 atomic session record 前验证会话代次、登录会话 ID 与 refreshToken 未发生切换或注销
        syncSessionStateFromStorage()
        if (
          sessionGeneration !== startGen ||
          currentLoginSessionId !== startLoginSessionId ||
          currentSessionIdentity !== startIdentity ||
          getRefreshToken() !== startRefreshToken ||
          !getToken()
        ) {
          return { ok: false, stale: true, accessToken: null }
        }
        const nextAccess = payload.data.accessToken
        const nextRefresh = payload.data.refreshToken || startRefreshToken
        const savedUser = getSavedUser()
        const nextRev = getCredentialRevision() + 1
        writeAtomicSessionRecord({
          userIdentity: computeUserIdentity(savedUser),
          loginSessionId: currentLoginSessionId,
          credentialRevision: nextRev,
          accessToken: nextAccess,
          refreshToken: nextRefresh,
          user: savedUser || {},
        })
        lastObservedToken = nextAccess
        lastObservedCredRev = nextRev
        currentSessionIdentity = computeSessionIdentity(savedUser, nextAccess, currentLoginSessionId)
        dispatchSessionEvent('nanshan-admin-token-rotated', {
          sessionGeneration,
          sessionIdentity: currentSessionIdentity,
          credentialRevision: nextRev,
        })
        broadcastSessionMessage('session-rotated', {
          loginSessionId: currentLoginSessionId,
          credentialRevision: nextRev,
        })
        return { ok: true, stale: false, accessToken: nextAccess }
      } catch {
        const adoptedToken = checkSiblingTabRotated(startLoginSessionId, startRefreshToken, startCredRev)
        if (adoptedToken) {
          return { ok: true, stale: false, adoptedFromSiblingTab: true, accessToken: adoptedToken }
        }
        syncSessionStateFromStorage()
        const isStale = sessionGeneration !== startGen || currentLoginSessionId !== startLoginSessionId
        return { ok: false, stale: isStale, transient: true, accessToken: null }
      }
    }

    if (typeof navigator !== 'undefined' && navigator.locks && typeof navigator.locks.request === 'function') {
      return navigator.locks.request('nanshan_admin_auth_refresh', executeRefresh)
    }
    return executeRefresh()
  }

  const promise = runLockedRefresh()

  const flightRecord = {
    sessionGeneration: startGen,
    loginSessionId: startLoginSessionId,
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
      event.key !== SESSION_RECORD_KEY &&
      event.key !== TOKEN_KEY &&
      event.key !== USER_KEY &&
      event.key !== REFRESH_KEY &&
      event.key !== LOGIN_SESSION_KEY &&
      event.key !== CRED_REV_KEY
    ) {
      return
    }
    syncSessionStateFromStorage()
  })
}

if (sessionChannel) {
  sessionChannel.onmessage = () => {
    syncSessionStateFromStorage()
  }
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
  dedupe = true,
} = {}) {
  const url = buildUrl(path, params)

  const isGet = method.toUpperCase() === 'GET'

  // GET 去重：同 URL 在途请求共享一次。
  // 仅对未传 signal 且启用 dedupe 的 GET 去重，避免与 useAbortable / adminQueryCache 的取消或失效语义冲突。
  if (isGet && !signal && dedupe) {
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
  const reqLoginSessionId = currentLoginSessionId
  const reqCredRev = getCredentialRevision()
  const startedAuthenticated = Boolean(getToken())

  const makeStaleSessionError = () => {
    const staleErr = new Error('会话已切换')
    staleErr.status = 401
    staleErr.code = 'STALE_SESSION'
    return staleErr
  }

  const assertSessionActive = () => {
    syncSessionStateFromStorage()
    if (sessionGeneration !== reqSessionGen || currentLoginSessionId !== reqLoginSessionId) {
      throw makeStaleSessionError()
    }
    if (startedAuthenticated && !getToken()) {
      throw makeStaleSessionError()
    }
  }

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

  assertSessionActive()

  let resp
  try {
    resp = await request(buildHeaders())
  } catch (err) {
    if (err && (err.name === 'AbortError' || err.name === 'TimeoutError')) throw err
    assertSessionActive()
    // 网络失败：GET 重试一次（非取消/超时且会话未切换），其余直接抛。
    if (isGet && !signal?.aborted) {
      try {
        resp = await request(buildHeaders())
      } catch (retryErr) {
        if (retryErr && (retryErr.name === 'AbortError' || retryErr.name === 'TimeoutError')) throw retryErr
        assertSessionActive()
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

  assertSessionActive()

  // access token 过期：静默续期一次并重放原请求
  if (resp.status === 401 && !skipAuthRefresh && getToken()) {
    assertSessionActive()
    const refreshResult = await refreshAccessToken()
    if (refreshResult?.ok) {
      if (signal?.aborted) {
        const abortErr = new Error('The operation was aborted.')
        abortErr.name = 'AbortError'
        throw abortErr
      }
      assertSessionActive()
      resp = await request(buildHeaders())
      assertSessionActive()
    } else if (refreshResult?.stale || sessionGeneration !== reqSessionGen || currentLoginSessionId !== reqLoginSessionId) {
      // 旧会话的 401 不得清除新会话
      throw makeStaleSessionError()
    } else if (refreshResult?.transient) {
      // 临时网络/网关故障不得错误注销有效会话
      const netErr = new Error('会话续期网络异常，请稍后重试')
      netErr.code = 'NETWORK_ERROR'
      netErr.status = 0
      if (!skipErrorToast) notifyError(netErr)
      throw netErr
    } else {
      // 最终校验：若在此期间其他 Tab 已轮转凭证或会话已切换，禁止清除会话
      syncSessionStateFromStorage()
      if (sessionGeneration !== reqSessionGen || currentLoginSessionId !== reqLoginSessionId) {
        throw makeStaleSessionError()
      }
      // 会话彻底失效（refresh 明确失效/缺失）
      if (guestOn401) {
        // 公共列表/详情页：静默降级为游客视图，不强制跳登录。
        return null
      }
      const clearResult = await clearSessionIfCurrent(reqLoginSessionId, reqCredRev)
      if (!clearResult?.cleared) {
        throw makeStaleSessionError()
      }
      if (typeof window !== 'undefined' && window.location?.pathname && !window.location.pathname.startsWith('/login') && typeof window.location.assign === 'function') {
        window.location.assign('/login')
      }
    }
  }

  const payload = await resp.json().catch(error => {
    if (error?.name === 'AbortError') throw error
    return {}
  })
  assertSessionActive()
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
