/**
 * 生产配置 vs 草稿配置的业务化 Diff（发布预览 / 回滚预览共用）。
 *
 * 约束（对应验收 AI-D 系列）：
 * - 输入 activeConfiguration / draftConfiguration（后端 /config 的 activeConfiguration
 *   与草稿 configuration，两者都含 providers / models / routes 数组）。
 * - 输出按业务对象分类：新增 / 修改 / 停用 / 启用 / 删除 / 顺序调整，覆盖服务、模型、业务分配三类。
 * - 必须保留顺序差异：模型与服务的数组顺序、业务分配 targets 的主备顺序都单独表达，
 *   「主备顺序调整」不得被折叠成普通修改。
 * - 密钥信息不进入 Diff：配置里只有 credential_ids 引用（UUID），Diff 进一步只输出
 *   「密钥组合」的数量与增减，不输出任何密钥标识或密钥材料。
 */

export const SCENE_LABELS = {
  intent_routing: '智能对话 · 意图识别',
  recommendation_rerank: '科技成果匹配',
  achievement_evaluation: '成果智能评估',
  graph_analysis: '知识图谱分析',
}

const MODEL_FIELD_LABELS = {
  name: '展示名称',
  provider_id: '所属服务',
  upstream_id: '上游模型标识',
  kind: '模型类型',
  capabilities: '能力标签',
  credential_ids: '密钥组合',
  parameters: '调用参数',
  context_window: '上下文窗口',
  output_limit: '最大输出长度',
  enabled: '启用状态',
}

const PROVIDER_FIELD_LABELS = {
  name: '展示名称',
  url: '连接地址',
  adapter: '接口协议',
  boundary: '网络边界',
  enabled: '启用状态',
}

const ROUTE_FIELD_LABELS = {
  targets: '主备编排',
  parameters: '调用参数',
  automatic_failover: '自动容灾',
  failure_threshold: '失败阈值（次）',
  cooldown_seconds: '冷却时间（秒）',
  failure_window: '失败窗口（次）',
  minimum_samples: '最小样本数（次）',
  failure_rate_threshold: '失败率阈值',
  recovery_successes: '恢复所需成功次数（次）',
}

export const PARAMETER_LABELS = {
  temperature: '温度',
  top_p: '核采样',
  max_output_tokens: '最大输出 Token',
  presence_penalty: '存在惩罚',
  frequency_penalty: '频率惩罚',
  reasoning_effort: '推理强度',
  thinking_enabled: '思考模式',
  timeout_seconds: '超时时间（秒）',
  max_concurrency: '最大并发',
}

const ADAPTER_LABELS = { openai: 'OpenAI 兼容', hermes: 'Hermes', qwen_compatible: '通义兼容' }
const BOUNDARY_LABELS = { internal: '内网服务', approved_external: '已审批外部服务' }
const KIND_LABELS = { generation: '生成模型', embedding: '向量模型' }
const CAPABILITY_LABELS = {
  text: '文本',
  json: '结构化输出',
  stream: '流式',
  reasoning: '推理',
  tools: '工具调用',
  vision: '视觉',
  embedding: '向量化',
}
const REASONING_LABELS = { low: '低', medium: '中', high: '高' }

const EMPTY_CONFIGURATION = { providers: [], models: [], routes: [] }

function normalize(configuration) {
  const source = configuration || EMPTY_CONFIGURATION
  return {
    version: source.version ?? null,
    contentHash: source.contentHash ?? null,
    providers: Array.isArray(source.providers) ? source.providers : [],
    models: Array.isArray(source.models) ? source.models : [],
    routes: Array.isArray(source.routes) ? source.routes : [],
  }
}

function renderScalar(value) {
  if (value === null || value === undefined || value === '') return '未设置'
  if (value === true) return '开启'
  if (value === false) return '关闭'
  return String(value)
}

function renderValue(field, value, context = {}) {
  if (field === 'credential_ids') {
    const count = Array.isArray(value) ? value.length : 0
    return `${count} 把`
  }
  if (field === 'capabilities') {
    const list = Array.isArray(value) ? value : []
    return list.length ? list.map((cap) => CAPABILITY_LABELS[cap] || cap).join('、') : '未设置'
  }
  if (field === 'targets') {
    const names = Array.isArray(value) ? value : []
    return names.length
      ? names.map((id) => context.modelNames?.get(id) || id).join(' → ')
      : '未设置'
  }
  if (field === 'provider_id') return context.modelNames?.get(value) || renderScalar(value)
  if (field === 'kind') return KIND_LABELS[value] || renderScalar(value)
  if (field === 'adapter') return ADAPTER_LABELS[value] || renderScalar(value)
  if (field === 'boundary') return BOUNDARY_LABELS[value] || renderScalar(value)
  if (field === 'reasoning_effort') return REASONING_LABELS[value] || renderScalar(value)
  if (field === 'enabled') return value ? '启用' : '停用'
  return renderScalar(value)
}

function parameterChanges(beforeParams, afterParams) {
  const before = beforeParams || {}
  const after = afterParams || {}
  const fields = new Set([...Object.keys(before), ...Object.keys(after)])
  const changes = []
  for (const field of fields) {
    const beforeValue = before[field] ?? null
    const afterValue = after[field] ?? null
    if (beforeValue === afterValue) continue
    changes.push({
      field: `parameters.${field}`,
      label: `调用参数 · ${PARAMETER_LABELS[field] || field}`,
      before: beforeValue,
      after: afterValue,
      beforeText: renderScalar(beforeValue),
      afterText: renderScalar(afterValue),
    })
  }
  return changes
}

function credentialDelta(beforeIds, afterIds) {
  const before = new Set((beforeIds || []).map(String))
  const after = new Set((afterIds || []).map(String))
  return {
    added: [...after].filter((id) => !before.has(id)).length,
    removed: [...before].filter((id) => !after.has(id)).length,
  }
}

function orderChanged(beforeIds, afterIds) {
  const before = (beforeIds || []).map(String)
  const after = (afterIds || []).map(String)
  if (before.length !== after.length) return true
  return before.some((id, index) => id !== after[index])
}

function diffCollection(beforeItems, afterItems, { keyField, labelField, fieldLabels, context, kindName }) {
  const before = new Map(beforeItems.map((item) => [String(item[keyField]), item]))
  const after = new Map(afterItems.map((item) => [String(item[keyField]), item]))
  const entries = []

  afterItems.forEach((item, index) => {
    const id = String(item[keyField])
    const previous = before.get(id)
    const label = item[labelField] || id
    if (!previous) {
      entries.push({
        kind: 'added',
        id,
        label,
        orderBefore: null,
        orderAfter: index + 1,
        changes: [],
      })
      return
    }
    const changes = []
    for (const [field, fieldLabel] of Object.entries(fieldLabels)) {
      if (field === 'enabled' || field === 'credential_ids' || field === 'parameters' || field === 'targets') continue
      const beforeValue = previous[field]
      const afterValue = item[field]
      const same = field === 'capabilities' || field === 'credential_ids'
        ? JSON.stringify([...(beforeValue || [])]) === JSON.stringify([...(afterValue || [])])
        : beforeValue === afterValue
      if (same) continue
      changes.push({
        field,
        label: fieldLabel,
        before: beforeValue,
        after: afterValue,
        beforeText: renderValue(field, beforeValue, context),
        afterText: renderValue(field, afterValue, context),
      })
    }
    if (kindName === 'model') {
      // parameters / credential_ids 的变化计入内容修改；密钥只输出数量与增减，不输出标识
      changes.push(...parameterChanges(previous.parameters, item.parameters))
      const delta = credentialDelta(previous.credential_ids, item.credential_ids)
      if (delta.added || delta.removed) {
        changes.push({
          field: 'credential_ids',
          label: '密钥组合',
          before: (previous.credential_ids || []).length,
          after: (item.credential_ids || []).length,
          beforeText: `${(previous.credential_ids || []).length} 把`,
          afterText: `${(item.credential_ids || []).length} 把`,
          credentialDelta: delta,
        })
      }
    }
    if (kindName === 'route') {
      changes.push(...parameterChanges(previous.parameters, item.parameters))
      const beforeTargets = previous.targets || []
      const afterTargets = item.targets || []
      const sameSet = beforeTargets.length === afterTargets.length
        && beforeTargets.every((id) => afterTargets.includes(id))
      if (sameSet && orderChanged(beforeTargets, afterTargets)) {
        changes.push({
          field: 'targets',
          label: '主备编排',
          before: beforeTargets,
          after: afterTargets,
          beforeText: renderValue('targets', beforeTargets, context),
          afterText: renderValue('targets', afterTargets, context),
          orderOnly: true,
        })
      } else if (!sameSet) {
        changes.push({
          field: 'targets',
          label: '主备编排',
          before: beforeTargets,
          after: afterTargets,
          beforeText: renderValue('targets', beforeTargets, context),
          afterText: renderValue('targets', afterTargets, context),
          orderOnly: orderChanged(beforeTargets, afterTargets),
        })
      }
    }

    const enabledBefore = Boolean(previous.enabled)
    const enabledAfter = Boolean(item.enabled)
    const contentChanged = changes.length > 0
    if (enabledBefore !== enabledAfter) {
      changes.push({
        field: 'enabled',
        label: fieldLabels.enabled,
        before: enabledBefore,
        after: enabledAfter,
        beforeText: renderValue('enabled', enabledBefore, context),
        afterText: renderValue('enabled', enabledAfter, context),
      })
    }

    let kind = 'modified'
    if (!contentChanged && enabledBefore !== enabledAfter) {
      kind = enabledAfter ? 'enabled' : 'disabled'
    } else if (!contentChanged) {
      kind = 'unchanged'
    }

    const beforeIndex = beforeItems.findIndex((entry) => String(entry[keyField]) === id)
    entries.push({
      kind,
      id,
      label: item[labelField] || id,
      orderBefore: beforeIndex + 1,
      orderAfter: index + 1,
      changes,
    })
  })

  beforeItems.forEach((item, index) => {
    const id = String(item[keyField])
    if (after.has(id)) return
    entries.push({
      kind: 'removed',
      id,
      label: item[labelField] || id,
      orderBefore: index + 1,
      orderAfter: null,
      changes: [],
    })
  })

  const orderOnly = !entries.some((entry) => entry.kind !== 'unchanged')
    && orderChanged(beforeItems.map((i) => String(i[keyField])), afterItems.map((i) => String(i[keyField])))
  if (orderOnly) {
    entries.push({
      kind: 'reordered',
      id: `${kindName}-order`,
      label: kindName === 'model' ? '模型列表顺序' : kindName === 'provider' ? '服务列表顺序' : '业务分配顺序',
      orderBefore: null,
      orderAfter: null,
      changes: [],
      beforeOrder: beforeItems.map((i) => String(i[keyField])),
      afterOrder: afterItems.map((i) => String(i[keyField])),
    })
  }

  return entries.filter((entry) => entry.kind !== 'unchanged')
}

function summarizeEntry(entry, kindName) {
  const noun = kindName === 'model' ? '模型' : kindName === 'provider' ? '服务' : '业务模型分配'
  const name = kindName === 'route' ? SCENE_LABELS[entry.id] || entry.label : `「${entry.label}」`
  switch (entry.kind) {
    case 'added':
      return `新增${noun}${name}`
    case 'removed':
      return `删除${noun}${name}`
    case 'disabled':
      return `停用${noun}${name}`
    case 'enabled':
      return `启用${noun}${name}`
    case 'reordered':
      return `调整${entry.label}`
    case 'modified': {
      const parts = entry.changes.map((change) => {
        if (change.orderOnly) return `主备顺序调整（${change.beforeText} → ${change.afterText}）`
        return `${change.label} ${change.beforeText} → ${change.afterText}`
      })
      return `修改${noun}${name}：${parts.join('；')}`
    }
    default:
      return `${noun}${name}`
  }
}

/**
 * 计算生产 → 草稿的配置差异。
 * @param {object|null} activeConfiguration 生产配置（可为 null = 尚未发布）
 * @param {object|null} draftConfiguration 草稿配置
 * @returns {{
 *   hasChanges: boolean,
 *   baseline: {version: number|null, contentHash: string|null}|null,
 *   models: Array, providers: Array, routes: Array,
 *   counts: object, summaryLines: string[], orderChanges: Array,
 * }}
 */
export function computeConfigDiff(activeConfiguration, draftConfiguration) {
  const active = normalize(activeConfiguration)
  const draft = normalize(draftConfiguration)

  const modelNames = new Map()
  for (const model of [...draft.models, ...active.models]) {
    if (!modelNames.has(model.id)) modelNames.set(model.id, model.name || model.id)
  }
  for (const provider of [...draft.providers, ...active.providers]) {
    if (!modelNames.has(provider.id)) modelNames.set(provider.id, provider.name || provider.id)
  }
  const context = { modelNames }

  const providers = diffCollection(active.providers, draft.providers, {
    keyField: 'id',
    labelField: 'name',
    fieldLabels: PROVIDER_FIELD_LABELS,
    context,
    kindName: 'provider',
  })
  const models = diffCollection(active.models, draft.models, {
    keyField: 'id',
    labelField: 'name',
    fieldLabels: MODEL_FIELD_LABELS,
    context,
    kindName: 'model',
  })
  const routes = diffCollection(active.routes, draft.routes, {
    keyField: 'scene',
    labelField: 'scene',
    fieldLabels: ROUTE_FIELD_LABELS,
    context,
    kindName: 'route',
  })
  for (const entry of routes) {
    entry.label = SCENE_LABELS[entry.id] || entry.id
    if (entry.kind === 'reordered') entry.label = '业务分配顺序'
  }

  const orderChanges = []
  for (const [collection, beforeItems, afterItems, keyField] of [
    ['providers', active.providers, draft.providers, 'id'],
    ['models', active.models, draft.models, 'id'],
    ['routes', active.routes, draft.routes, 'scene'],
  ]) {
    const beforeOrder = beforeItems.map((item) => String(item[keyField]))
    const afterOrder = afterItems.map((item) => String(item[keyField]))
    const sameSet = beforeOrder.length === afterOrder.length && beforeOrder.every((id) => afterOrder.includes(id))
    if (sameSet && beforeOrder.join('|') !== afterOrder.join('|')) {
      orderChanges.push({
        collection,
        label: collection === 'providers' ? '服务列表顺序' : collection === 'models' ? '模型列表顺序' : '业务分配顺序',
        before: beforeOrder,
        after: afterOrder,
      })
    }
  }

  const countKinds = (entries) => {
    const counts = { added: 0, removed: 0, modified: 0, disabled: 0, enabled: 0, reordered: 0 }
    for (const entry of entries) {
      if (counts[entry.kind] !== undefined) counts[entry.kind] += 1
    }
    return counts
  }

  const counts = {
    providers: countKinds(providers),
    models: countKinds(models),
    routes: countKinds(routes),
  }

  const summaryLines = [
    ...providers.map((entry) => summarizeEntry(entry, 'provider')),
    ...models.map((entry) => summarizeEntry(entry, 'model')),
    ...routes.map((entry) => summarizeEntry(entry, 'route')),
    ...orderChanges.map((change) => `调整${change.label}`),
  ]

  const hasChanges = summaryLines.length > 0

  return {
    hasChanges,
    baseline: activeConfiguration ? { version: active.version, contentHash: active.contentHash } : null,
    providers,
    models,
    routes,
    counts,
    orderChanges,
    summaryLines,
  }
}
