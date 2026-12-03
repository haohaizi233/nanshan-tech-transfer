import { reactive } from 'vue'
import { api } from '../api/client.js'

export const adminStepUpState = reactive({
  visible: false,
  purpose: '',
  targetResource: '',
  requestDigest: '',
  operation: null,
  title: '安全二次认证',
  description: '',
  resolve: null,
  reject: null,
})

function stableJson(obj) {
  const keys = Object.keys(obj).sort()
  const sorted = {}
  for (const k of keys) {
    sorted[k] = obj[k]
  }
  return JSON.stringify(sorted)
}

export async function computeAdminRequestDigest(purpose, payload) {
  if (!purpose || !purpose.startsWith('admin_') || !payload || typeof payload !== 'object') {
    return ''
  }
  let relevant = null
  if (purpose === 'admin_grant' || purpose === 'admin_update') {
    relevant = {
      roleCode: String(payload.roleCode || '').trim(),
      dataScope: String(payload.dataScope || 'all').trim(),
    }
  } else if (purpose === 'admin_role_update') {
    const perms = Array.isArray(payload.permissions)
      ? [...new Set(payload.permissions.map((x) => String(x || '').trim()).filter(Boolean))].sort()
      : []
    relevant = {
      permissions: perms,
      dataScope: String(payload.dataScope || '').trim(),
    }
  } else if (purpose === 'admin_ai_strategy_publish' || purpose === 'admin_ai_taxonomy_publish') {
    relevant = {
      expectedActiveVersion: String(payload.expectedActiveVersion || '').trim(),
      paramsHash: String(payload.paramsHash || payload.contentHash || '').trim(),
    }
  }
  if (!relevant) return ''
  const raw = `${purpose}:${stableJson(relevant)}`
  if (typeof crypto !== 'undefined' && crypto.subtle) {
    const buf = new TextEncoder().encode(raw)
    const hash = await crypto.subtle.digest('SHA-256', buf)
    return Array.from(new Uint8Array(hash))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('')
  }
  return ''
}

/**
 * 发起管理员高危操作二次认证弹窗，仅在内存中返回一次性 stepUpGrant（绝不写入 localStorage）。
 */
export async function requestAdminStepUp({
  purpose,
  targetResource,
  title = '安全二次认证',
  description = '执行该高危管理操作前，请先完成二次身份认证。',
  requestPayload = null,
}) {
  if (adminStepUpState.visible) throw new Error('请先完成当前二次认证')
  const operation = { ...requestPayload }
  const prepared = await api('/me/security/step-up/prepare', {
    method: 'POST',
    body: { purpose, targetResource: String(targetResource ?? ''), operation },
  })
  if (adminStepUpState.visible) throw new Error('请先完成当前二次认证')
  return new Promise((resolve, reject) => {
    adminStepUpState.purpose = String(purpose || '')
    adminStepUpState.targetResource = prepared.targetResource
    adminStepUpState.requestDigest = prepared.requestDigest
    adminStepUpState.operation = operation
    adminStepUpState.title = title
    adminStepUpState.description = description
    adminStepUpState.resolve = resolve
    adminStepUpState.reject = reject
    adminStepUpState.visible = true
  })
}

export function resolveAdminStepUp(result) {
  const fn = adminStepUpState.resolve
  adminStepUpState.visible = false
  adminStepUpState.resolve = null
  adminStepUpState.reject = null
  adminStepUpState.operation = null
  if (fn) fn(result)
}

export function cancelAdminStepUp(reason = '用户取消二次认证') {
  const fn = adminStepUpState.reject
  adminStepUpState.visible = false
  adminStepUpState.resolve = null
  adminStepUpState.reject = null
  adminStepUpState.operation = null
  if (fn) {
    const err = new Error(reason)
    err.cancelled = true
    fn(err)
  }
}
