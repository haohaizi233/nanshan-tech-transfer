/**
 * 访问密钥管理（多密钥并存 + 主备排序的数据基础）。
 *
 * 安全约定：
 * - 密钥明文只在保存请求体中出现一次；Step-up 预览与界面只出现 SHA-256 摘要。
 * - 列表接口只返回元数据（id / provider / 时间戳 / 状态），永远不返回密钥内容。
 * - 撤销与新增都走 Step-up（purpose: admin_ai_runtime_credential）。
 */

import { shallowRef } from 'vue'
import { requestAdminStepUp } from '../../utils/adminStepUp'
import { AI_RUNTIME_BASE } from './useAiRuntimeConfig.js'

async function sha256Hex(text) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export function useAiCredentials({ config, actions }) {
  const credentials = shallowRef([])
  let mounted = true

  async function load() {
    const rows = await config.requests.createChannel('credentials').run(`${AI_RUNTIME_BASE}/credentials`, {
      skipErrorToast: true,
    })
    if (rows && mounted) credentials.value = rows
    return rows
  }

  /** 某服务下可选（未撤销、未失效）的密钥 */
  function usableFor(providerId) {
    return credentials.value.filter(
      (row) => row.provider_id === providerId && !row.revoked_at && !row.invalidated_at,
    )
  }

  function displayLabel(row) {
    return `密钥 · ${String(row.id).slice(-8)}`
  }

  function statusOf(row) {
    if (row.revoked_at) return { label: '已撤销', tone: 'neutral' }
    if (row.invalidated_at) return { label: '已失效', tone: 'danger' }
    return { label: '可用', tone: 'success' }
  }

  async function confirmed(path, body, { purpose, target, description, preview }) {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose,
      targetResource: target,
      description,
      requestPayload: preview,
    })
    if (!mounted) return null
    return config.requests.createChannel('write').run(`${AI_RUNTIME_BASE}${path}`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body,
      skipErrorToast: true,
    })
  }

  /**
   * 新增或轮换密钥。previousId 非空表示「更换」：旧密钥保留链路，新密钥接管。
   */
  async function createCredential({ providerId, previousId = null, secret }) {
    const key = String(secret || '').trim()
    if (!key) throw new Error('请填写访问密钥')
    const id = crypto.randomUUID()
    const secretHash = await sha256Hex(key)
    const metadata = { id, providerId, previousId, revision: config.revision.value }
    return confirmed(
      '/credentials',
      { ...metadata, secret: key },
      {
        purpose: 'admin_ai_runtime_credential',
        target: id,
        description: previousId ? '确认更换访问密钥？旧密钥将被替换。' : '确认保存新的访问密钥？',
        preview: { ...metadata, secretHash },
      },
    )
  }

  async function revokeCredential(row) {
    return confirmed(
      `/credentials/${row.id}/revoke`,
      { revision: config.revision.value },
      {
        purpose: 'admin_ai_runtime_credential',
        target: row.id,
        description: '撤销后，正在排队的请求也将停止使用此密钥。',
        preview: { id: row.id, providerId: row.provider_id },
      },
    )
  }

  function dispose() {
    mounted = false
  }

  return { credentials, load, usableFor, displayLabel, statusOf, createCredential, revokeCredential, dispose, actions }
}
