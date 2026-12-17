/**
 * 模型注册表操作（全部落在草稿上，发布前不影响生产）：
 * 新增 / 编辑（自动资源 ID、已存在 ID 不变）、连接检测、模型发现、
 * 以及「配置状态 / 验证状态 / 实际运行状态」三维推导。
 */

import { computed } from 'vue'
import {
  deriveConfigStatus,
  deriveRuntimeStatus,
  deriveVerifyStatus,
  statusMeta,
} from '../../utils/ai-runtime/modelStatus.js'
import { generateResourceId, isValidResourceId } from '../../utils/ai-runtime/resourceId.js'
import { AI_RUNTIME_BASE } from './useAiRuntimeConfig.js'

export const EMPTY_MODEL = () => ({
  id: '',
  name: '',
  provider_id: '',
  upstream_id: '',
  kind: 'generation',
  enabled: false,
  capabilities: ['text', 'json'],
  credential_ids: [],
  parameters: {},
  context_window: null,
  output_limit: null,
})

export function useAiModelRegistry({ config, actions }) {
  const models = computed(() => config.draft.value.models || [])

  function modelById(id) {
    return models.value.find((item) => item.id === id) || null
  }

  /** 三维状态推导；realtimeLookup(modelId) 返回 /health/realtime 的模型行（可缺省） */
  function modelStatus(model, realtimeLookup = () => null) {
    const activeModel = config.activeModelById(model.id)
    const configStatus = deriveConfigStatus(model, {
      activeModel,
      activeEnabled: activeModel ? Boolean(activeModel.enabled) : null,
    })
    const verifyStatus = deriveVerifyStatus(model, config.verified.value[model.id] || null)
    const runtimeStatus = deriveRuntimeStatus(realtimeLookup(model.id), {
      hasFallbackActivity: Boolean(realtimeLookup(model.id)?.fallbackActivity),
    })
    return {
      config: { key: configStatus, ...statusMeta(configStatus, 'config') },
      verify: { key: verifyStatus, ...statusMeta(verifyStatus, 'verify') },
      runtime: { key: runtimeStatus, ...statusMeta(runtimeStatus, 'runtime') },
    }
  }

  /** 新建模型草稿：自动资源 ID（符合后端 Slug 约束，与现有 ID 不冲突） */
  function createModelDraft(hint = '') {
    const next = EMPTY_MODEL()
    next.id = generateResourceId('model', models.value.map((item) => item.id), hint)
    return next
  }

  /**
   * 保存模型到草稿。已存在资源的 ID 不允许改变；
   * parameters 里的空串 / null 会被剔除（后端字段可空但不接受空串）。
   */
  async function saveModel(value) {
    const model = {
      ...value,
      parameters: Object.fromEntries(
        Object.entries(value.parameters || {}).filter(([, setting]) => setting !== '' && setting !== null && setting !== undefined),
      ),
    }
    const exists = modelById(model.id)
    if (!exists && !isValidResourceId(model.id)) {
      throw new Error('模型标识不符合要求，仅支持小写字母、数字、连字符与下划线')
    }
    const configuration = JSON.parse(JSON.stringify(config.draft.value))
    configuration.models = [...configuration.models.filter((item) => item.id !== model.id), model]
    const result = await config.writeDraft(configuration)
    return result
  }

  /** 连接检测：通过后服务端按连接指纹登记 verified */
  async function probeModel(model) {
    const result = await config.requests.createChannel('write').run(`${AI_RUNTIME_BASE}/models/test`, {
      method: 'POST',
      body: { revision: config.revision.value, modelId: model.id },
      skipErrorToast: true,
    })
    return result
  }

  /** 拉取服务方模型列表（失败不阻断，允许手动填写上游模型标识） */
  async function discoverModels(providerId, credentialId) {
    const rows = await config.requests.createChannel('write').run(
      `${AI_RUNTIME_BASE}/providers/${providerId}/discover-models`,
      {
        method: 'POST',
        body: { revision: config.revision.value, credentialId },
        skipErrorToast: true,
      },
    )
    return rows || []
  }

  return {
    models,
    modelById,
    modelStatus,
    createModelDraft,
    saveModel,
    probeModel,
    discoverModels,
    actions,
  }
}
