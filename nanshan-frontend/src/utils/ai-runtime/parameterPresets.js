/**
 * 调用参数预设（回答风格 / 详细程度 / 任务等待）。
 *
 * 预设值映射到后端真实参数（modules/ai_runtime/schema.py Parameters）：
 *   回答风格 → temperature + top_p
 *   详细程度 → max_output_tokens
 *   任务等待 → timeout_seconds
 * 任一组的值与所有预设都不一致时，展示为「自定义」（CUSTOM）。
 * 数值边界与后端 Field 约束保持一致，避免提交时才被 Schema 拒绝。
 */

export const CUSTOM = 'custom'

/** 与后端 Parameters 字段约束一致（strict 数值，越界会被 Schema 拒绝） */
export const PARAM_LIMITS = {
  temperature: { min: 0, max: 2, step: 0.1, label: '温度', hint: '越高越发散，越低越稳定' },
  top_p: { min: 0, max: 1, step: 0.05, label: '核采样', hint: '累计概率截断，1 表示不截断', exclusiveMin: true },
  max_output_tokens: { min: 1, max: 8192, step: 1, label: '最大输出 Token', integer: true },
  presence_penalty: { min: -2, max: 2, step: 0.1, label: '存在惩罚', hint: '正值抑制重复提及旧话题' },
  frequency_penalty: { min: -2, max: 2, step: 0.1, label: '频率惩罚', hint: '正值降低用词重复' },
  reasoning_effort: { label: '推理强度', options: ['low', 'medium', 'high'] },
  thinking_enabled: { label: '思考模式', boolean: true },
  timeout_seconds: { min: 0.25, max: 180, step: 5, label: '超时时间（秒）' },
  max_concurrency: { min: 1, max: 64, step: 1, label: '最大并发', integer: true, hint: '并发上限属于模型级配置' },
}

export const PRESET_GROUPS = [
  {
    key: 'answerStyle',
    label: '回答风格',
    description: '控制输出的发散程度',
    fields: ['temperature', 'top_p'],
    options: [
      {
        key: 'precise',
        label: '严谨精确',
        description: '适合评估、核对与结论性输出',
        params: { temperature: 0.2, top_p: 0.9 },
      },
      {
        key: 'balanced',
        label: '均衡',
        description: '日常问答与匹配推荐',
        params: { temperature: 0.6, top_p: 1 },
      },
      {
        key: 'creative',
        label: '创意发散',
        description: '适合文案润色与方案构思',
        params: { temperature: 1, top_p: 0.95 },
      },
    ],
  },
  {
    key: 'detailLevel',
    label: '详细程度',
    description: '控制单次回答的输出长度',
    fields: ['max_output_tokens'],
    options: [
      { key: 'brief', label: '精简', description: '短回答，几百字内', params: { max_output_tokens: 512 } },
      { key: 'standard', label: '适中', description: '常规分析与解释', params: { max_output_tokens: 2048 } },
      { key: 'detailed', label: '详尽', description: '长报告与完整评估', params: { max_output_tokens: 4096 } },
    ],
  },
  {
    key: 'waiting',
    label: '任务等待',
    description: '控制单次调用允许的最长等待时间',
    fields: ['timeout_seconds'],
    options: [
      { key: 'fast', label: '快速响应', description: '超时 15 秒，适合在线交互', params: { timeout_seconds: 15 } },
      { key: 'normal', label: '常规', description: '超时 45 秒，适合多数任务', params: { timeout_seconds: 45 } },
      { key: 'extended', label: '长任务', description: '超时 120 秒，适合评估类长推理', params: { timeout_seconds: 120 } },
    ],
  },
]

export function presetGroup(groupKey) {
  return PRESET_GROUPS.find((group) => group.key === groupKey) || null
}

export function presetOption(groupKey, optionKey) {
  return presetGroup(groupKey)?.options.find((option) => option.key === optionKey) || null
}

function valuesEqual(field, left, right) {
  const a = left ?? null
  const b = right ?? null
  if (a === null || b === null) return a === b
  if (field === 'thinking_enabled') return Boolean(a) === Boolean(b)
  return Number(a) === Number(b)
}

/**
 * 识别当前参数落在哪个预设上；与所有预设都不一致时返回 CUSTOM。
 * 只比较该预设组拥有的字段，其他字段（如惩罚项）不影响识别。
 */
export function matchPreset(groupKey, params = {}) {
  const group = presetGroup(groupKey)
  if (!group) return CUSTOM
  for (const option of group.options) {
    const matched = group.fields.every((field) => valuesEqual(field, params[field], option.params[field]))
    if (matched) return option.key
  }
  return CUSTOM
}

/**
 * 应用预设：只覆盖该组拥有的字段，其余字段原样保留。
 * @returns {object} 新的参数对象（不修改入参）
 */
export function applyPreset(groupKey, optionKey, params = {}) {
  const group = presetGroup(groupKey)
  const option = presetOption(groupKey, optionKey)
  if (!group || !option) return { ...params }
  const next = { ...params }
  for (const field of group.fields) next[field] = option.params[field]
  return next
}

/** 预设组当前选择：{ key, label, isCustom }，用于下拉框展示（手动值显示「自定义」） */
export function describeSelection(groupKey, params = {}) {
  const key = matchPreset(groupKey, params)
  if (key === CUSTOM) return { key: CUSTOM, label: '自定义', isCustom: true }
  const option = presetOption(groupKey, key)
  return { key, label: option?.label || '自定义', isCustom: false }
}

/** 按字段边界收敛数值（滑块 / 数字输入共用） */
export function clampParameter(field, value) {
  const limits = PARAM_LIMITS[field]
  if (!limits || limits.boolean || limits.options) return value
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return null
  let next = Math.min(limits.max, Math.max(limits.min, numeric))
  if (limits.exclusiveMin && next <= limits.min) next = limits.min + limits.step
  if (limits.integer) next = Math.round(next)
  return next
}

/**
 * 表单原始输入 → 后端参数值。
 * 空串 / null / undefined 一律归一为 null（表示「未设置」，后端字段可空）。
 */
export function coerceParameterValue(field, raw) {
  const limits = PARAM_LIMITS[field]
  if (!limits) return raw ?? null
  if (raw === '' || raw === null || raw === undefined) return null
  if (limits.boolean) return Boolean(raw)
  if (limits.options) return limits.options.includes(raw) ? raw : null
  const numeric = Number(raw)
  if (!Number.isFinite(numeric)) return null
  return clampParameter(field, numeric)
}

/** 高级参数（不属于任何预设组，始终显示实际值） */
export const ADVANCED_FIELDS = ['presence_penalty', 'frequency_penalty', 'reasoning_effort', 'thinking_enabled', 'max_concurrency']
