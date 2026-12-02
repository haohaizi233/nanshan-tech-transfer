export const DETAIL_KEY_LABELS = {
  templateId: '短信模板 ID',
  signId: '短信签名 ID',
  credentialsConfigured: '凭证已配置',
  acceptedToday: '今日受理数',
  failedToday: '今日失败数',
  verifiedToday: '今日核验数',
  smtpHost: 'SMTP 服务器',
  smtpPort: 'SMTP 端口',
  tlsMode: '加密方式',
  fromName: '发件人名称',
  miniappConfigured: '小程序认证已配置',
  miniappEnabled: '小程序登录',
  appidConfigured: 'AppID 已配置',
  appidMasked: '小程序 AppID',
  secretConfigured: 'AppSecret',
  webConfigured: '网页扫码登录',
  webEnabled: '网页扫码启用',
  wechatHealthStatus: '凭证验证',
  loginToday: '今日登录',
  loginSuccessToday: '登录成功',
  loginFailedToday: '登录失败',
  boundUsers: '已绑定用户',
  agentConfigured: 'Agent 已配置',
  featureEnabled: 'AI 功能已启用',
  chatRunsEnabled: '持久化对话已启用',
  enabled: '已启用',
  storageType: '存储方式',
  apiAlive: 'API 存活',
  businessReady: '核心业务就绪',
  appVersion: '应用版本',
  databaseReady: '数据库就绪',
  schemaCompatible: 'Schema 兼容',
  requiredSchemaVersion: '要求 Schema 版本',
  redisReady: 'Redis 就绪',
  configured: '已配置',
  reachable: '服务可达',
  modelConfigured: '模型已配置',
  protocolCompatible: '协议兼容',
  chatWorkerAlive: 'Worker 存活',
  chatWorkerHeartbeatFresh: '心跳正常',
  capacity: '并发容量',
  executionSlotsAvailable: '可用执行槽位',
  activeChatTasks: '运行中任务',
  queuedChatTasks: '排队中任务',
  oldestQueuedTaskAgeSeconds: '最久排队耗时(秒)',
  oldestRunningTaskAgeSeconds: '最久运行耗时(秒)',
  lastFailureReason: '最近失败原因',
  evaluationWorkerAlive: '评测 Worker 状态',
  running: '运行中',
  lastSuccess: '最近成功时间',
  lastError: '最近异常',
  writable: '目录可写',
  tablesReady: '治理表就绪',
}

const VALUE_MAP = {
  local: '本地存储',
  unknown: '未知',
  alive: '运行中',
  stale: '停滞',
}

export function formatDetailKey(key) {
  return DETAIL_KEY_LABELS[key] || String(key || '')
}

export function formatDetailValue(val) {
  if (val === true) return '是'
  if (val === false) return '否'
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'string' && Object.prototype.hasOwnProperty.call(VALUE_MAP, val)) {
    return VALUE_MAP[val]
  }
  return String(val)
}

export function formatMetricValue(val) {
  if (val === null || val === undefined) return '暂无统计数据'
  return String(val)
}

export function formatCheckTime(iso) {
  if (!iso) return '尚未检测'
  return String(iso).replace('T', ' ').slice(0, 19)
}

export function resolveWechatCardState(item, checkResult = null, isChecking = false) {
  const health = checkResult || item?.health || {}
  const status = health.status || (!item?.configured ? 'not_configured' : !item?.enabled ? 'disabled' : 'unverified')
  const errCode = health.errorCode || null

  if (isChecking) {
    return { tone: 'info', label: '检测中…', verifyLabel: '检测中…' }
  }
  if (!item?.configured || status === 'not_configured') {
    return { tone: 'neutral', label: '未配置', verifyLabel: '未配置' }
  }
  if (!item?.enabled || status === 'disabled') {
    return { tone: 'neutral', label: '已配置未启用', verifyLabel: '未启用' }
  }
  if (status === 'healthy') {
    return { tone: 'success', label: '已启用 · 正常', verifyLabel: '正常' }
  }
  if (status === 'unverified') {
    return { tone: 'info', label: '已启用 · 待检测', verifyLabel: '待检测' }
  }
  if (errCode === 'INVALID_APPID' || errCode === 'INVALID_SECRET') {
    return { tone: 'danger', label: '凭证无效', verifyLabel: '凭证无效' }
  }
  return { tone: 'warning', label: '网络/服务异常', verifyLabel: health.message || '异常' }
}
