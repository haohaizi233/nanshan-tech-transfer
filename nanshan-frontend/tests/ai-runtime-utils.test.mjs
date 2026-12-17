import test from 'node:test'
import assert from 'node:assert/strict'
import { computeConfigDiff, SCENE_LABELS } from '../src/utils/ai-runtime/configDiff.js'
import {
  ADVANCED_FIELDS,
  CUSTOM,
  PARAM_LIMITS,
  applyPreset,
  clampParameter,
  coerceParameterValue,
  describeSelection,
  matchPreset,
} from '../src/utils/ai-runtime/parameterPresets.js'
import {
  describeHealthEvent,
  errorMeta,
  formatRetryAfter,
  isRetryable,
} from '../src/utils/ai-runtime/runtimeErrorMessages.js'
import {
  CONFIG_STATUS,
  RUNTIME_STATUS,
  VERIFY_STATUS,
  deriveConfigStatus,
  deriveRuntimeStatus,
  deriveVerifyStatus,
} from '../src/utils/ai-runtime/modelStatus.js'
import { generateResourceId, isValidResourceId } from '../src/utils/ai-runtime/resourceId.js'

const CRED_A = '11111111-1111-1111-1111-111111111111'
const CRED_B = '22222222-2222-2222-2222-222222222222'

function model(id, name, extra = {}) {
  return {
    id,
    name,
    provider_id: 'svc-1',
    upstream_id: `up-${id}`,
    kind: 'generation',
    capabilities: ['text'],
    credential_ids: [CRED_A],
    parameters: { temperature: 0.7 },
    context_window: 8192,
    output_limit: 2048,
    enabled: true,
    ...extra,
  }
}

function route(scene, targets, extra = {}) {
  return {
    scene,
    targets,
    parameters: {},
    automatic_failover: true,
    failure_threshold: 3,
    cooldown_seconds: 15,
    failure_window: 8,
    minimum_samples: 5,
    failure_rate_threshold: 0.7,
    recovery_successes: 1,
    ...extra,
  }
}

function configuration(models = [], routes = [], providers = [{ id: 'svc-1', name: '内网服务', url: 'https://a.example/v1', adapter: 'openai', boundary: 'internal', enabled: true }]) {
  return { version: 1, contentHash: 'hash-1', providers, models, routes }
}

// ---------- configDiff ----------

test('computeConfigDiff 新增模型 / 服务 / 业务分配', () => {
  const diff = computeConfigDiff(null, configuration([model('m1', '模型一')], [route('intent_routing', ['m1'])]))
  assert.equal(diff.hasChanges, true)
  assert.equal(diff.baseline, null)
  assert.equal(diff.models[0].kind, 'added')
  assert.equal(diff.providers[0].kind, 'added')
  assert.equal(diff.routes[0].kind, 'added')
  assert.equal(diff.routes[0].label, SCENE_LABELS.intent_routing)
  assert.ok(diff.summaryLines.some((line) => line.includes('新增模型「模型一」')))
})

test('computeConfigDiff 停用 / 启用 / 删除模型分档正确', () => {
  const active = configuration([model('m1', '模型一'), model('m2', '模型二'), model('m3', '模型三')])
  const draft = configuration([
    model('m1', '模型一', { enabled: false }),
    model('m2', '模型二', { enabled: true, parameters: { temperature: 0.1 } }),
    model('m4', '模型四'),
  ])
  const diff = computeConfigDiff(active, draft)
  const byId = Object.fromEntries(diff.models.map((entry) => [entry.id, entry]))
  assert.equal(byId.m1.kind, 'disabled')
  assert.equal(byId.m2.kind, 'modified') // 内容也变 → 修改（含启用状态变化）
  assert.equal(byId.m3.kind, 'removed')
  assert.equal(byId.m4.kind, 'added')
  assert.ok(diff.summaryLines.some((line) => line.includes('停用模型「模型一」')))
  assert.ok(diff.summaryLines.some((line) => line.includes('删除模型「模型三」')))
})

test('computeConfigDiff 修改模型输出字段级明细（参数 → 调用参数 · 温度）', () => {
  const active = configuration([model('m1', '模型一')])
  const draft = configuration([model('m1', '模型一', { parameters: { temperature: 0.2 }, upstream_id: 'up-new' })])
  const diff = computeConfigDiff(active, draft)
  const entry = diff.models[0]
  assert.equal(entry.kind, 'modified')
  const fields = entry.changes.map((change) => change.field)
  assert.ok(fields.includes('upstream_id'))
  assert.ok(fields.includes('parameters.temperature'))
  const paramChange = entry.changes.find((change) => change.field === 'parameters.temperature')
  assert.equal(paramChange.beforeText, '0.7')
  assert.equal(paramChange.afterText, '0.2')
})

test('computeConfigDiff 密钥信息不泄露：只输出数量与增减', () => {
  const active = configuration([model('m1', '模型一', { credential_ids: [CRED_A] })])
  const draft = configuration([model('m1', '模型一', { credential_ids: [CRED_A, CRED_B] })])
  const diff = computeConfigDiff(active, draft)
  const serialized = JSON.stringify(diff)
  assert.ok(!serialized.includes(CRED_A), 'Diff 不得出现密钥标识')
  assert.ok(!serialized.includes(CRED_B), 'Diff 不得出现密钥标识')
  const change = diff.models[0].changes.find((item) => item.field === 'credential_ids')
  assert.equal(change.beforeText, '1 把')
  assert.equal(change.afterText, '2 把')
  assert.deepEqual(change.credentialDelta, { added: 1, removed: 0 })
})

test('computeConfigDiff 保留模型列表顺序差异', () => {
  const active = configuration([model('m1', '一'), model('m2', '二'), model('m3', '三')])
  const draft = configuration([model('m3', '三'), model('m1', '一'), model('m2', '二')])
  const diff = computeConfigDiff(active, draft)
  assert.equal(diff.hasChanges, true)
  assert.equal(diff.models.length, 1)
  assert.equal(diff.models[0].kind, 'reordered')
  assert.equal(diff.orderChanges.length, 1)
  assert.equal(diff.orderChanges[0].collection, 'models')
  assert.deepEqual(diff.orderChanges[0].after, ['m3', 'm1', 'm2'])
})

test('computeConfigDiff 主备顺序调整单独表达为 orderOnly，不与普通修改混淆', () => {
  const active = configuration([model('m1', '一'), model('m2', '二')], [route('intent_routing', ['m1', 'm2'])])
  const draft = configuration([model('m1', '一'), model('m2', '二')], [route('intent_routing', ['m2', 'm1'])])
  const diff = computeConfigDiff(active, draft)
  const entry = diff.routes[0]
  assert.equal(entry.kind, 'modified')
  const targetsChange = entry.changes.find((change) => change.field === 'targets')
  assert.equal(targetsChange.orderOnly, true)
  assert.equal(targetsChange.beforeText, '一 → 二')
  assert.equal(targetsChange.afterText, '二 → 一')
  assert.ok(diff.summaryLines.some((line) => line.includes('主备顺序调整')))
})

test('computeConfigDiff 无变化时 hasChanges 为 false', () => {
  const active = configuration([model('m1', '一')], [route('intent_routing', ['m1'])])
  const diff = computeConfigDiff(active, configuration([model('m1', '一')], [route('intent_routing', ['m1'])]))
  assert.equal(diff.hasChanges, false)
  assert.equal(diff.summaryLines.length, 0)
})

test('computeConfigDiff 服务字段修改（连接地址）与容灾参数变化', () => {
  const active = configuration([], [route('intent_routing', ['m1'], { cooldown_seconds: 15 })])
  const draftConfig = configuration([], [route('intent_routing', ['m1'], { cooldown_seconds: 60, automatic_failover: false })])
  draftConfig.providers = [{ ...active.providers[0], url: 'https://b.example/v1' }]
  const diff = computeConfigDiff(active, draftConfig)
  const provider = diff.providers[0]
  assert.equal(provider.kind, 'modified')
  assert.ok(provider.changes.some((change) => change.field === 'url'))
  const routeEntry = diff.routes[0]
  const fields = routeEntry.changes.map((change) => change.field)
  assert.ok(fields.includes('cooldown_seconds'))
  assert.ok(fields.includes('automatic_failover'))
})

// ---------- parameterPresets ----------

test('matchPreset 识别预设，手动值显示自定义', () => {
  assert.equal(matchPreset('answerStyle', { temperature: 0.2, top_p: 0.9 }), 'precise')
  assert.equal(matchPreset('answerStyle', { temperature: 0.5 }), CUSTOM)
  assert.equal(matchPreset('detailLevel', { max_output_tokens: 2048 }), 'standard')
  assert.equal(matchPreset('waiting', { timeout_seconds: 15 }), 'fast')
  assert.equal(describeSelection('answerStyle', { temperature: 1, top_p: 0.95 }).label, '创意发散')
  assert.deepEqual(describeSelection('detailLevel', { max_output_tokens: 999 }), { key: CUSTOM, label: '自定义', isCustom: true })
})

test('applyPreset 只覆盖本组字段，其余字段保留', () => {
  const next = applyPreset('answerStyle', 'precise', { temperature: 0.9, max_output_tokens: 512, presence_penalty: 0.4 })
  assert.equal(next.temperature, 0.2)
  assert.equal(next.top_p, 0.9)
  assert.equal(next.max_output_tokens, 512)
  assert.equal(next.presence_penalty, 0.4)
})

test('clampParameter / coerceParameterValue 遵循后端边界', () => {
  assert.equal(clampParameter('temperature', 9), 2)
  assert.equal(clampParameter('temperature', -1), 0)
  assert.equal(clampParameter('top_p', 0), 0.05) // 后端 gt=0 → 不能为 0
  assert.equal(clampParameter('max_concurrency', 2.6), 3) // 整数收敛
  assert.equal(clampParameter('timeout_seconds', 1000), 180)
  assert.equal(coerceParameterValue('temperature', ''), null)
  assert.equal(coerceParameterValue('temperature', 'abc'), null)
  assert.equal(coerceParameterValue('max_output_tokens', '2048'), 2048)
  assert.equal(coerceParameterValue('thinking_enabled', true), true)
  assert.equal(coerceParameterValue('reasoning_effort', 'ultra'), null)
})

test('预设组字段与 PARAM_LIMITS / 高级字段划分完整', () => {
  const presetFields = new Set(['temperature', 'top_p', 'max_output_tokens', 'timeout_seconds'])
  for (const field of ADVANCED_FIELDS) assert.ok(!presetFields.has(field))
  for (const field of ['temperature', 'top_p', 'max_output_tokens', 'presence_penalty', 'frequency_penalty', 'reasoning_effort', 'thinking_enabled', 'timeout_seconds', 'max_concurrency']) {
    assert.ok(PARAM_LIMITS[field], `PARAM_LIMITS 缺少 ${field}`)
  }
})

// ---------- runtimeErrorMessages ----------

test('errorMeta 覆盖后端关键错误分类并给出可操作建议', () => {
  for (const category of ['credential_invalid', 'address_not_approved', 'model_test_required', 'rate_limited', 'quota_exhausted', 'route_unavailable', 'circuit_open', 'configuration_missing', 'timeout', 'model_busy']) {
    const meta = errorMeta(category)
    assert.ok(meta.label && meta.summary && meta.action, `${category} 文案不完整`)
    assert.ok(['danger', 'warning', 'neutral'].includes(meta.tone))
  }
  assert.equal(errorMeta('credential_invalid').retryable, false)
  assert.equal(errorMeta('rate_limited').retryable, true)
  assert.equal(isRetryable('timeout'), true)
})

test('errorMeta 未知分类走兜底且不暴露原始技术串', () => {
  const meta = errorMeta('something_brand_new')
  assert.equal(meta.label, '未知错误')
  assert.ok(!JSON.stringify(meta).includes('something_brand_new'))
  assert.equal(errorMeta(null).label, '未知错误')
})

test('formatRetryAfter / describeHealthEvent 文案', () => {
  assert.equal(formatRetryAfter(300), '约 5 分钟后可重试')
  assert.equal(formatRetryAfter(20), '约 20 秒后可重试')
  assert.equal(formatRetryAfter(0), '')
  assert.equal(describeHealthEvent('circuit_recovered'), '已恢复调用')
  assert.ok(describeHealthEvent('circuit_open', 'rate_limited').includes('触发限流'))
})

// ---------- modelStatus / resourceId ----------

test('deriveConfigStatus 三态区分：未发布 / 待发布修改 / 待发布停用', () => {
  const active = model('m1', '一')
  assert.equal(deriveConfigStatus(model('m9', '新'), { activeModel: null }), CONFIG_STATUS.NOT_PUBLISHED)
  assert.equal(deriveConfigStatus(active, { activeModel: active }), CONFIG_STATUS.ACTIVE)
  assert.equal(
    deriveConfigStatus(model('m1', '一', { parameters: { temperature: 0.1 } }), { activeModel: active }),
    CONFIG_STATUS.PENDING_CHANGES,
  )
  assert.equal(
    deriveConfigStatus(model('m1', '一', { enabled: false }), { activeModel: active }),
    CONFIG_STATUS.PENDING_DISABLE,
  )
})

test('deriveVerifyStatus 能力未覆盖 → 需重新检测', () => {
  const m = model('m1', '一', { capabilities: ['text', 'json'] })
  assert.equal(deriveVerifyStatus(m, null), VERIFY_STATUS.UNTESTED)
  assert.equal(deriveVerifyStatus(m, { fingerprint: 'f', capabilities: ['text'] }), VERIFY_STATUS.STALE)
  assert.equal(deriveVerifyStatus(m, { fingerprint: 'f', capabilities: ['text', 'json', 'stream'] }), VERIFY_STATUS.PASSED)
})

test('deriveRuntimeStatus 只信任真实采集数据', () => {
  assert.equal(deriveRuntimeStatus(null), RUNTIME_STATUS.NOT_COLLECTED)
  assert.equal(deriveRuntimeStatus({ circuit: 'closed', usableCredentials: 1 }), RUNTIME_STATUS.HEALTHY)
  assert.equal(deriveRuntimeStatus({ circuit: 'cooling', usableCredentials: 1 }), RUNTIME_STATUS.PAUSED)
  assert.equal(deriveRuntimeStatus({ circuit: 'probing', usableCredentials: 1 }), RUNTIME_STATUS.RECOVERING)
  assert.equal(deriveRuntimeStatus({ circuit: 'closed', usableCredentials: 0 }), RUNTIME_STATUS.CREDENTIAL_ATTENTION)
  assert.equal(deriveRuntimeStatus({ circuit: 'closed', usableCredentials: 1 }, { hasFallbackActivity: true }), RUNTIME_STATUS.FALLBACK)
})

test('generateResourceId 符合 Slug 约束且唯一', () => {
  assert.equal(isValidResourceId('svc-abc123'), true)
  assert.equal(isValidResourceId('-abc'), false)
  assert.equal(isValidResourceId('Abc'), false)
  const ids = new Set()
  for (let i = 0; i < 20; i += 1) {
    const id = generateResourceId('model', ids, 'GPT-4o 通用模型')
    assert.ok(isValidResourceId(id), `生成的 ID 不合法：${id}`)
    ids.add(id)
  }
  assert.equal(ids.size, 20)
})
