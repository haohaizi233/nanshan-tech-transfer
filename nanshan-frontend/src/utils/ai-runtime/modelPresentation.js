/**
 * P10-R2：三维状态 → 表现层视图模型（纯函数，不改变后端语义）。
 *
 * 目标：一个模型只展示 1 个主状态 + 最多 1 条次级说明 + 配置列文字，
 * 取代原先「配置/检测/运行」三个同等权重胶囊标签的堆叠。
 *
 * 规则（与安全语义一致）：
 * - 检测通过 ≠ 生产环境运行正常；未采集不得显示正常。
 * - 草稿停用但线上仍使用时，明确展示"待发布停用"并保留线上仍在用。
 * - 检测失败/配置已变化时，主状态降级为可操作提示，技术细节放入次级说明。
 */
import { CONFIG_STATUS, VERIFY_STATUS, RUNTIME_STATUS } from './modelStatus.js'

export const PRESENTATION = {
  RUNNING: 'running',
  DEGRADED: 'degraded',
  FALLBACK: 'fallback',
  ATTENTION: 'attention',
  NOT_LIVE: 'not_live',
  UNCOLLECTED: 'uncollected',
  CONFIG_ONLY: 'config_only',
}

/**
 * @param {object} status modelStatus 输出 { config, verify, runtime }（含 key/label/tone）
 * @param {object} opts { activeInUse, productionNote } 线上引用信息
 */
export function resolveModelPresentationState(status, opts = {}) {
  const configKey = status?.config?.key
  const verifyKey = status?.verify?.key
  const runtimeKey = status?.runtime?.key
  const activeInUse = Boolean(opts.activeInUse)

  // 1) 线上仍在用但草稿已停用：最需要管理员注意，优先展示
  if (configKey === CONFIG_STATUS.PENDING_DISABLE && activeInUse) {
    return {
      key: PRESENTATION.ATTENTION,
      tone: 'warning',
      label: '待发布停用',
      secondary: '线上仍在使用，发布后才会停止调用',
      configLabel: '草稿已停用 · 线上在用',
    }
  }

  // 2) 运行状态是权威（只信真实采集）
  if (runtimeKey === RUNTIME_STATUS.CREDENTIAL_ATTENTION) {
    return { key: PRESENTATION.ATTENTION, tone: 'danger', label: '密钥需要处理', secondary: '请检查或更换访问密钥', configLabel: status.config.label }
  }
  if (runtimeKey === RUNTIME_STATUS.PAUSED) {
    return { key: PRESENTATION.ATTENTION, tone: 'danger', label: '暂停调用', secondary: '熔断已触发，等待恢复探测', configLabel: status.config.label }
  }
  if (runtimeKey === RUNTIME_STATUS.RECOVERING || runtimeKey === RUNTIME_STATUS.FLUCTUATING) {
    return { key: PRESENTATION.DEGRADED, tone: 'warning', label: runtimeKey === RUNTIME_STATUS.RECOVERING ? '正在恢复' : '服务波动', secondary: '系统正在自动处理', configLabel: status.config.label }
  }
  if (runtimeKey === RUNTIME_STATUS.FALLBACK) {
    return { key: PRESENTATION.FALLBACK, tone: 'warning', label: '自动备用中', secondary: '首选模型不可用，已切换备用', configLabel: status.config.label }
  }
  if (runtimeKey === RUNTIME_STATUS.HEALTHY) {
    return {
      key: PRESENTATION.RUNNING, tone: 'success', label: '运行正常',
      secondary: verifyKey === VERIFY_STATUS.PASSED ? '最近检测通过' : '',
      configLabel: status.config.label,
    }
  }

  // 3) 未采集：绝不冒充正常；按配置状态给出可行动语义
  if (configKey === CONFIG_STATUS.NOT_PUBLISHED) {
    return { key: PRESENTATION.NOT_LIVE, tone: 'neutral', label: '尚未上线', secondary: '配置仍在草稿，未产生运行数据', configLabel: '待发布' }
  }
  if (configKey === CONFIG_STATUS.PENDING_CHANGES) {
    return { key: PRESENTATION.CONFIG_ONLY, tone: 'warning', label: '有未发布修改', secondary: '线上运行数据未采集', configLabel: '待发布' }
  }
  if (configKey === CONFIG_STATUS.PENDING_DISABLE) {
    return { key: PRESENTATION.NOT_LIVE, tone: 'warning', label: activeInUse ? '待发布停用' : '草稿已停用', secondary: activeInUse ? '线上仍在使用' : '', configLabel: '待发布停用' }
  }

  // 4) 三维状态中的验证失败 / 需要重新检测，作为次级说明（不覆盖主状态的真实性）
  if (verifyKey === VERIFY_STATUS.FAILED) {
    return { key: PRESENTATION.CONFIG_ONLY, tone: 'danger', label: '检测未通过', secondary: '配置可用，但连接检测失败', configLabel: status.config.label }
  }
  if (verifyKey === VERIFY_STATUS.STALE) {
    return { key: PRESENTATION.CONFIG_ONLY, tone: 'warning', label: '配置已变化', secondary: '需要重新执行连接检测', configLabel: status.config.label }
  }
  return { key: PRESENTATION.UNCOLLECTED, tone: 'neutral', label: '暂无运行数据', secondary: '未采集到实时运行状态', configLabel: status.config.label }
}

/** 运行概览指标：只把真实 healthy 计入"运行正常"，未采集单独计数。 */
export function deriveOverview(models, statusResolver) {
  let healthy = 0
  let uncollected = 0
  let attention = 0
  for (const model of models) {
    const status = statusResolver(model)
    if (status?.runtime?.key === RUNTIME_STATUS.HEALTHY) healthy += 1
    else if (status?.runtime?.key === RUNTIME_STATUS.NOT_COLLECTED) uncollected += 1
    else attention += 1
  }
  return {
    modelCount: models.length,
    healthy,
    uncollected,
    attention,
    // 有未采集时不报百分比，避免把缺失数据当成正常
    healthPercent: uncollected > 0 || !models.length ? null : Math.round((healthy / models.length) * 100),
  }
}
