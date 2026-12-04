import { resolveServiceOrigin } from './api-origin.js'

const LOCAL_MEDIA_SCHEME = /^(wxfile:|file:|blob:|data:)/i
const INTERNAL_FILE_PATH = /^\/api\/tech-transfer\/v1\/files\/\d+$/
const FILE_TOKEN_PATTERN = /^\d+:\d+:\d+:[0-9a-f]{64}$/i

export function isLocalMediaUrl(url) {
  return LOCAL_MEDIA_SCHEME.test(String(url || ''))
}

export function isImageMedia(item) {
  if (!item) return false
  const role = String(item.role || '')
  if (role === 'image' || role === 'cover' || role === 'gallery') return true
  if (String(item.mimeType || '').indexOf('image/') === 0) return true
  return /\.(png|jpe?g|gif|webp|bmp|heic)$/i.test(String(item.name || item.url || item.localPath || ''))
}

function resolvePageOrigin(pageLocation) {
  try {
    if (pageLocation && pageLocation.origin && pageLocation.origin !== 'null') {
      return String(pageLocation.origin).replace(/\/$/, '')
    }
    if (pageLocation && pageLocation.hostname) {
      const protocol = pageLocation.protocol === 'https:' ? 'https:' : 'http:'
      const port = String(pageLocation.port || '')
      const defaultPort = protocol === 'https:' ? '443' : '80'
      const portSuffix = port && port !== defaultPort ? `:${port}` : ''
      return `${protocol}//${pageLocation.hostname}${portSuffix}`
    }
  } catch (e) {
    // ignore
  }
  return ''
}

function parseUrlStrict(raw) {
  const text = String(raw || '').trim()
  if (!text || text.startsWith('//')) return null
  try {
    const parsed = new URL(text)
    if (parsed.username || parsed.password) return null
    return parsed
  } catch (e) {
    return null
  }
}

function effectivePort(parsed) {
  if (parsed.port) return String(parsed.port)
  if (parsed.protocol === 'https:') return '443'
  if (parsed.protocol === 'http:') return '80'
  return ''
}

function isLocalDevHost(hostname) {
  const host = String(hostname || '').toLowerCase()
  return host === 'localhost' || host === '127.0.0.1' || host === '[::1]' || host === '::1'
}

function isAllowedMediaProtocol(parsed, env = {}, pageLocation = globalThis.location) {
  if (!parsed) return false
  if (parsed.protocol === 'https:') return true
  if (parsed.protocol !== 'http:') return false
  const localAllowed = env.allowInsecureHttp === true || env.appEnv === 'local' || env.hostMode === 'local'
  if (!localAllowed) return false
  const host = parsed.hostname.toLowerCase()
  if (isLocalDevHost(host)) return true
  const pageHost = String(pageLocation?.hostname || '').toLowerCase()
  return Boolean(env.hostMode === 'local' && pageHost && host === pageHost)
}

function isRefreshToken(token, options = {}) {
  if (options && options.tokenType === 'refresh') return true
  const parts = String(token || '').trim().split('.')
  if (parts.length !== 3) return false
  try {
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
    const json = typeof atob === 'function' ? atob(padded) : Buffer.from(padded, 'base64').toString('utf8')
    const payload = JSON.parse(json)
    return payload && payload.type === 'refresh'
  } catch (e) {
    return false
  }
}

export function isTrustedInternalFileUrl(rawUrl, env = {}, pageLocation = globalThis.location) {
  const raw = String(rawUrl || '').trim()
  const parsed = parseUrlStrict(raw)
  if (!parsed) return false
  if (!isAllowedMediaProtocol(parsed, env, pageLocation)) return false

  const trustedOrigin = resolveServiceOrigin(env, pageLocation) || resolvePageOrigin(pageLocation)
  const trusted = parseUrlStrict(trustedOrigin)
  if (!trusted) return false
  if (parsed.protocol !== trusted.protocol) return false
  if (parsed.hostname.toLowerCase() !== trusted.hostname.toLowerCase()) return false
  if (effectivePort(parsed) !== effectivePort(trusted)) return false

  if (/%2f|%5c|%2e/i.test(raw.split('?')[0].split('#')[0])) return false
  return INTERNAL_FILE_PATH.test(parsed.pathname)
}

export function resolveMediaUrl(url, env = {}, pageLocation = globalThis.location) {
  const value = String(url || '').trim()
  if (!value) return ''
  if (value.startsWith('//')) return value
  if (isLocalMediaUrl(value) || /^https?:\/\//i.test(value)) return value
  const origin = resolveServiceOrigin(env, pageLocation) || resolvePageOrigin(pageLocation)
  const path = value.startsWith('/') ? value : `/${value}`
  return `${origin}${path}`
}

export function withMediaAccessToken(url, token, env = {}, pageLocation = globalThis.location, options = {}) {
  const value = String(url || '').trim()
  const tok = String(token || '').trim()
  if (!value || !tok || isLocalMediaUrl(value)) return value
  if (isRefreshToken(tok, options)) return value
  if (!isTrustedInternalFileUrl(value, env, pageLocation)) return value

  const parsed = parseUrlStrict(value)
  if (!parsed) return value
  if (parsed.searchParams.has('file_token') || parsed.searchParams.has('access_token')) return value

  const paramName = options.paramName === 'file_token' || FILE_TOKEN_PATTERN.test(tok)
    ? 'file_token'
    : (options.allowLegacyAccessToken === false ? '' : 'access_token')
  if (!paramName) return value

  parsed.searchParams.set(paramName, tok)
  return parsed.toString()
}

/** 发布预览优先本地临时文件；详情页把相对 /files/:id 补成可请求地址。 */
export function mediaDisplayUrl(item, env = {}, token = '', pageLocation = globalThis.location) {
  if (!item) return ''
  if (item.localPath) return item.localPath
  const resolved = resolveMediaUrl(item.url || item.thumbnailUrl, env, pageLocation)
  if (item.isPublic === true) return resolved
  if (item.fileToken) {
    return withMediaAccessToken(resolved, item.fileToken, env, pageLocation, { paramName: 'file_token' })
  }
  return withMediaAccessToken(resolved, token, env, pageLocation)
}

export function splitDemandAttachments(attachments = []) {
  const list = Array.isArray(attachments) ? attachments : []
  return {
    images: list.filter(isImageMedia),
    files: list.filter((item) => !isImageMedia(item)),
  }
}
