/**
 * 模型三类状态推导（禁止混合为一个 Boolean）：
 *
 * 1. 配置状态：尚未发布 / 线上使用中 / 有待发布修改 / 已停用 / 待发布停用
 * 2. 验证状态：尚未检测 / 检测通过 / 检测失败 / 配置已变化需重新检测
 * 3. 实际运行状态：正常运行 / 服务波动 / 自动备用中 / 暂停调用 / 正在恢复 / 密钥需要处理 / 尚未采集
 *
 * 「连接检测通过」不等价于「当前生产服务正常」；
 * 历史 24 小时成功率不直接等价于实时健康状态。
 */

export const CONFIG_STATUS = {
  NOT_PUBLISHED: 'not_published',
  ACTIVE: 'active',
  PENDING_CHANGES: 'pending_changes',
  DISABLED: 'disabled',
  PENDING_DISABLE: 'pending_disable',
}

export const VERIFY_STATUS = {
  UNTESTED: 'untested',
  PASSED: 'passed',
  FAILED: 'failed',
  STALE: 'stale',
}

export const RUNTIME_STATUS = {
  HEALTHY: 'healthy',
  FLUCTUATING: 'fluctuating',
  FALLBACK: 'fallback',
  PAUSED: 'paused',
  RECOVERING: 'recovering',
  CREDENTIAL_ATTENTION: 'credential_attention',
  NOT_COLLECTED: 'not_collected',
}

export const CONFIG_STATUS_META = {
  [CONFIG_STATUS.NOT_PUBLISHED]: { label: '尚未发布', tone: 'neutral' },
  [CONFIG_STATUS.ACTIVE]: { label: '线上使用中', tone: 'success' },
  [CONFIG_STATUS.PENDING_CHANGES]: { label: '有待发布修改', tone: 'warning' },
  [CONFIG_STATUS.DISABLED]: { label: '已停用', tone: 'neutral' },
  [CONFIG_STATUS.PENDING_DISABLE]: { label: '待发布停用', tone: 'warning' },
}

export const VERIFY_STATUS_META = {
  [VERIFY_STATUS.UNTESTED]: { label: '尚未检测', tone: 'neutral' },
  [VERIFY_STATUS.PASSED]: { label: '检测通过', tone: 'success' },
  [VERIFY_STATUS.FAILED]: { label: '检测失败', tone: 'danger' },
  [VERIFY_STATUS.STALE]: { label: '配置已变化，需要重新检测', tone: 'warning' },
}

export const RUNTIME_STATUS_META = {
  [RUNTIME_STATUS.HEALTHY]: { label: '正常运行', tone: 'success' },
  [RUNTIME_STATUS.FLUCTUATING]: { label: '服务波动', tone: 'warning' },
  [RUNTIME_STATUS.FALLBACK]: { label: '自动备用中', tone: 'warning' },
  [RUNTIME_STATUS.PAUSED]: { label: '暂停调用', tone: 'danger' },
  [RUNTIME_STATUS.RECOVERING]: { label: '正在恢复', tone: 'warning' },
  [RUNTIME_STATUS.CREDENTIAL_ATTENTION]: { label: '密钥需要处理', tone: 'danger' },
  [RUNTIME_STATUS.NOT_COLLECTED]: { label: '尚未采集', tone: 'neutral' },
}

function stableStringify(value) {
  if (value === undefined) return 'null'
  return JSON.stringify(value, (_key, val) => (val === undefined ? null : val))
}

/** 模型除展示名 / 启用位之外的内容指纹（与配置 Diff 共用口径） */
export function modelFingerprint(model) {
  if (!model) return ''
  return stableStringify({
    provider_id: model.provider_id,
    upstream_id: model.upstream_id,
    kind: model.kind,
    capabilities: [...(model.capabilities || [])].sort(),
    credential_ids: [...(model.credential_ids || [])].map(String),
    parameters: model.parameters || {},
    context_window: model.context_window ?? null,
    output_limit: model.output_limit ?? null,
  })
}

export function deriveConfigStatus(model, { activeModel = null, activeEnabled = null } = {}) {
  if (!model) return CONFIG_STATUS.NOT_PUBLISHED
  const wasActive = Boolean(activeModel)
  const wasEnabled = activeEnabled === null ? Boolean(activeModel?.enabled) : Boolean(activeEnabled)
  const sameContent = wasActive && modelFingerprint(activeModel) === modelFingerprint(model)
  const enabledChanged = wasActive && Boolean(activeModel.enabled) !== Boolean(model.enabled)

  if (!wasActive) return model.enabled ? CONFIG_STATUS.NOT_PUBLISHED : CONFIG_STATUS.DISABLED
  if (sameContent && !enabledChanged) {
    return model.enabled ? CONFIG_STATUS.ACTIVE : CONFIG_STATUS.DISABLED
  }
  if (!model.enabled && wasEnabled) return CONFIG_STATUS.PENDING_DISABLE
  if (model.enabled && !wasEnabled) return CONFIG_STATUS.PENDING_CHANGES
  return CONFIG_STATUS.PENDING_CHANGES
}

export function deriveVerifyStatus(model, verifiedEntry) {
  if (!verifiedEntry?.fingerprint) return VERIFY_STATUS.UNTESTED
  // 服务端在草稿保存时会按连接指纹清理过期检测结果；
  // 检测能力未覆盖当前声明能力时，视为配置已变化、需重新检测。
  const capabilities = verifiedEntry.capabilities || []
  const declared = [...(model?.capabilities || [])]
  const missing = declared.filter((cap) => !capabilities.includes(cap))
  if (missing.length) return VERIFY_STATUS.STALE
  return VERIFY_STATUS.PASSED
}

/**
 * 实际运行状态：只信任真实采集的运行数据。
 * @param {object} realtimeRow /health/realtime 的模型行（可能为 null = 未采集）
 * @param {object} opts { hasFallbackActivity, lastErrorCategory }
 */
export function deriveRuntimeStatus(realtimeRow, { hasFallbackActivity = false, lastErrorCategory = null } = {}) {
  if (!realtimeRow) return RUNTIME_STATUS.NOT_COLLECTED
  if (lastErrorCategory === 'credential_invalid' || (realtimeRow.usableCredentials ?? 1) === 0) {
    return RUNTIME_STATUS.CREDENTIAL_ATTENTION
  }
  if (realtimeRow.circuit === 'cooling' || realtimeRow.circuit === 'open') return RUNTIME_STATUS.PAUSED
  if (realtimeRow.circuit === 'probing') return RUNTIME_STATUS.RECOVERING
  if (hasFallbackActivity) return RUNTIME_STATUS.FALLBACK
  if (realtimeRow.circuit === 'closed') return RUNTIME_STATUS.HEALTHY
  return RUNTIME_STATUS.NOT_COLLECTED
}

export function statusMeta(status, dimension) {
  const tables = {
    config: CONFIG_STATUS_META,
    verify: VERIFY_STATUS_META,
    runtime: RUNTIME_STATUS_META,
  }
  return tables[dimension]?.[status] || { label: '未知状态', tone: 'neutral' }
}
