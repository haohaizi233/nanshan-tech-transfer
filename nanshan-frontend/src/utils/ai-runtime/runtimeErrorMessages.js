/**
 * AI 运行时错误分类 → 可操作的业务化文案。
 *
 * 分类取自后端 RuntimeFailure 的真实取值（modules/ai_runtime/ 下
 * adapter / security / admin / store / snapshots / runtime），逐条给出：
 *   label   —— 短标签（列表 / 角标用）
 *   summary —— 发生了什么（面向管理员，不暴露内部实现）
 *   action  —— 下一步做什么（必须可操作）
 *   tone    —— danger / warning / neutral
 *   retryable —— 稍后重试是否可能自行恢复
 */

export const ERROR_META = {
  // —— 访问密钥 ——
  credential_invalid: {
    label: '密钥无效',
    summary: '服务方拒绝了当前访问密钥，可能是密钥过期、被吊销或填写错误。',
    action: '在「密钥管理」中轮换该服务的密钥，重新执行连接检测后再发布。',
    tone: 'danger',
    retryable: false,
  },
  invalid_credential: {
    label: '密钥不合规',
    summary: '密钥内容不符合安全要求（长度或字符范围受限）。',
    action: '重新粘贴完整密钥，注意不要包含空格、换行或引号。',
    tone: 'danger',
    retryable: false,
  },
  credential_unavailable: {
    label: '密钥不可用',
    summary: '模型绑定的密钥已被撤销、失效，或不属于当前服务。',
    action: '为模型重新指定该服务下有效且未撤销的密钥。',
    tone: 'danger',
    retryable: false,
  },
  credential_encryption_unavailable: {
    label: '密钥加密不可用',
    summary: '服务端密钥加密组件暂不可用，密钥无法安全存取。',
    action: '联系平台管理员检查密钥加密配置，恢复后重试。',
    tone: 'danger',
    retryable: false,
  },
  access_denied: {
    label: '访问被拒绝',
    summary: '服务方拒绝访问，通常是账号权限不足或服务未开通该模型。',
    action: '核对服务方账号权限与模型开通状态，必要时更换密钥。',
    tone: 'danger',
    retryable: false,
  },

  // —— 连接与网络 ——
  address_not_approved: {
    label: '连接地址未获批准',
    summary: '服务地址不在允许清单内，或解析到的网络不符合安全边界要求。',
    action: '使用已审批的服务地址；如需接入新地址，先提交安全审批。',
    tone: 'danger',
    retryable: false,
  },
  network_error: {
    label: '网络异常',
    summary: '无法连通服务地址，或连接中途断开。',
    action: '确认服务可达后重新执行连接检测；持续失败时检查网络策略。',
    tone: 'warning',
    retryable: true,
  },
  timeout: {
    label: '调用超时',
    summary: '服务在超时时间内没有返回结果。',
    action: '可重试一次；频繁超时则提高该模型的超时时间或更换模型。',
    tone: 'warning',
    retryable: true,
  },
  stream_interrupted: {
    label: '流式输出中断',
    summary: '流式响应在传输过程中断开。',
    action: '重试即可；如持续中断，检查服务方的流式接口稳定性。',
    tone: 'warning',
    retryable: true,
  },
  upstream_unavailable: {
    label: '服务暂不可用',
    summary: '服务方返回不可用状态，可能在维护或过载。',
    action: '稍后重试；若持续不可用，启用备用模型或联系服务方。',
    tone: 'warning',
    retryable: true,
  },
  upstream_rejected: {
    label: '请求被拒绝',
    summary: '服务方拒绝了本次请求，原因未细分。',
    action: '核对请求参数与模型标识；必要时重新执行连接检测。',
    tone: 'warning',
    retryable: false,
  },

  // —— 模型与响应 ——
  model_unavailable: {
    label: '模型不可用',
    summary: '服务方返回该模型不存在或已下线。',
    action: '在「模型管理」中核对上游模型标识，或改用服务方提供的其他模型。',
    tone: 'danger',
    retryable: false,
  },
  model_not_ready: {
    label: '模型未就绪',
    summary: '模型未启用、所属服务已停用，或尚未绑定有效密钥。',
    action: '启用模型与服务，并绑定至少一把有效密钥后再发布。',
    tone: 'warning',
    retryable: false,
  },
  model_test_required: {
    label: '需要连接检测',
    summary: '模型配置变更后还没有通过连接检测，不能直接发布。',
    action: '在模型编辑面板执行「连接检测」，通过后再发布配置。',
    tone: 'warning',
    retryable: false,
  },
  model_busy: {
    label: '并发已满',
    summary: '该模型的并发占用已达上限。',
    action: '稍后重试，或提高模型的最大并发设置。',
    tone: 'warning',
    retryable: true,
  },
  invalid_parameters: {
    label: '参数不被接受',
    summary: '服务方拒绝了当前调用参数（如输出长度或温度超出允许范围）。',
    action: '在「调用参数」中恢复默认值后重试。',
    tone: 'warning',
    retryable: false,
  },
  invalid_response: {
    label: '响应格式异常',
    summary: '服务方返回的内容不是预期格式，无法解析。',
    action: '重试一次；持续出现则核对服务适配协议是否与服务方一致。',
    tone: 'warning',
    retryable: true,
  },
  empty_response: {
    label: '响应为空',
    summary: '服务方返回了空结果。',
    action: '重试一次；如持续为空，检查模型是否对该场景可用。',
    tone: 'warning',
    retryable: true,
  },
  response_too_large: {
    label: '响应超出限制',
    summary: '服务方返回的内容超过允许的大小上限。',
    action: '降低「最大输出 Token」后重试。',
    tone: 'warning',
    retryable: false,
  },
  truncated_output: {
    label: '输出被截断',
    summary: '输出达到长度上限被截断，结果可能不完整。',
    action: '提高「最大输出 Token」，或把任务拆分为更小的请求。',
    tone: 'warning',
    retryable: false,
  },
  content_blocked: {
    label: '内容被拦截',
    summary: '输入或输出触发了内容安全策略。',
    action: '调整输入内容后重试；误判时记录时间点并反馈平台管理员。',
    tone: 'warning',
    retryable: false,
  },
  sensitive_output: {
    label: '输出含敏感信息',
    summary: '输出触发了敏感信息保护策略，已被拦截。',
    action: '调整提示内容；如业务确需输出，联系平台管理员评估。',
    tone: 'warning',
    retryable: false,
  },
  discovery_unavailable: {
    label: '模型发现不可用',
    summary: '无法从服务方获取可用模型列表。',
    action: '可手动填写上游模型标识；稍后再试自动发现。',
    tone: 'neutral',
    retryable: true,
  },

  // —— 限流与配额 ——
  rate_limited: {
    label: '触发限流',
    summary: '服务方限制了请求频率。',
    action: '等待片刻自动恢复；频繁触发时降低该模型的最大并发。',
    tone: 'warning',
    retryable: true,
  },
  quota_exhausted: {
    label: '配额用尽',
    summary: '服务方额度已用完，需要等待配额恢复或续费。',
    action: '切换备用模型维持业务；联系服务方处理配额。',
    tone: 'danger',
    retryable: true,
  },

  // —— 配置治理 ——
  invalid_configuration: {
    label: '配置参数不合法',
    summary: '配置内容未通过校验（字段缺失、取值越界或引用不存在的资源）。',
    action: '按提示修正表单中的标红字段后重新保存。',
    tone: 'danger',
    retryable: false,
  },
  invalid_json: {
    label: '返回内容无法解析',
    summary: '服务方返回的内容不是合法 JSON。',
    action: '核对服务适配协议；自动发现失败时可手动填写模型标识。',
    tone: 'warning',
    retryable: true,
  },
  configuration_missing: {
    label: '缺少生效配置',
    summary: '尚未发布过任何配置版本，运行时无法路由请求。',
    action: '完成「添加模型 → 连接检测 → 发布配置」流程。',
    tone: 'danger',
    retryable: false,
  },
  configuration_unavailable: {
    label: '配置暂不可用',
    summary: '配置中心暂时无法读取生效配置。',
    action: '稍后重试；持续失败时联系平台管理员。',
    tone: 'danger',
    retryable: true,
  },
  configuration_integrity_error: {
    label: '配置完整性异常',
    summary: '生效配置未通过完整性校验，已停止对外提供服务。',
    action: '立即联系平台管理员核查配置快照。',
    tone: 'danger',
    retryable: false,
  },
  configuration_version_missing: {
    label: '配置版本不存在',
    summary: '要回滚到的配置版本已被清理或不存在。',
    action: '刷新版本列表后选择其他版本。',
    tone: 'warning',
    retryable: false,
  },
  configuration_version_not_active: {
    label: '配置版本已切换',
    summary: '执行期间生效版本发生变化，本次操作已中止。',
    action: '刷新页面查看最新配置后重新操作。',
    tone: 'warning',
    retryable: true,
  },

  // —— 路由与容灾 ——
  route_unavailable: {
    label: '业务场景无可用模型',
    summary: '该业务场景的所有候选模型当前都不可用。',
    action: '在「服务策略」中为该场景补充备用模型，或等待主模型恢复。',
    tone: 'danger',
    retryable: true,
  },
  circuit_open: {
    label: '熔断保护中',
    summary: '该模型连续失败后已自动暂停调用，正在冷却。',
    action: '等待自动恢复；也可在「运行监控」中查看失败原因并处理。',
    tone: 'warning',
    retryable: true,
  },
  provider_cooldown: {
    label: '服务冷却中',
    summary: '服务级熔断生效，该服务下所有模型暂停调用。',
    action: '等待冷却结束；持续冷却时检查服务方状态与密钥。',
    tone: 'warning',
    retryable: true,
  },
}

const FALLBACK_META = {
  label: '未知错误',
  summary: '出现了一个未归类的运行时问题。',
  action: '重试一次；若再次出现，请把发生时间与操作路径反馈给平台管理员。',
  tone: 'neutral',
  retryable: true,
}

const HEALTH_EVENT_LABELS = {
  circuit_open: '自动暂停调用',
  circuit_recovered: '已恢复调用',
}

/** 错误分类 → 文案（未知分类走兜底；返回对象不含原始技术分类，避免误展示） */
export function errorMeta(category) {
  return ERROR_META[category] || { ...FALLBACK_META }
}

export function isRetryable(category) {
  return Boolean(errorMeta(category).retryable)
}

/** 重试等待时间的可读表达：60 → 「约 1 分钟后可重试」 */
export function formatRetryAfter(seconds) {
  const value = Number(seconds)
  if (!Number.isFinite(value) || value <= 0) return ''
  if (value < 60) return `约 ${Math.ceil(value)} 秒后可重试`
  const minutes = Math.ceil(value / 60)
  if (minutes < 60) return `约 ${minutes} 分钟后可重试`
  return `约 ${Math.ceil(minutes / 60)} 小时后可重试`
}

/** 运行健康事件 → 业务化句子（运行监控时间线用） */
export function describeHealthEvent(event, category) {
  const label = HEALTH_EVENT_LABELS[event] || '运行状态变化'
  const meta = category ? errorMeta(category) : null
  if (event === 'circuit_open' && meta) return `因「${meta.label}」${label}`
  if (event === 'circuit_recovered') return label
  return meta ? `${label}（${meta.label}）` : label
}
