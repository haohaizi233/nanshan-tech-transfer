/**
 * AI 运行时配置中心（生产 / 草稿分离的数据源）。
 *
 * - 草稿：/config 的 draft（providers / models / routes），编辑与保存都在草稿上进行。
 * - 生产：/config 的 activeConfiguration（已发布版本的安全投影，不含任何密钥材料）。
 * - Diff：computeConfigDiff(activeConfiguration, draft)，供发布预览与卡片徽标共用。
 * 写草稿走 revision 乐观锁；过期时后端返回 conflict，由调用方提示刷新。
 */

import { computed, shallowRef } from 'vue'
import { useAbortable } from '../../api/useAbortable'
import { computeConfigDiff } from '../../utils/ai-runtime/configDiff.js'

export const AI_RUNTIME_BASE = '/admin/ai/runtime'

export function useAiRuntimeConfig({ requests = null } = {}) {
  const abortable = requests || useAbortable({ abortOnDeactivate: true })
  const state = shallowRef(null)
  const loading = shallowRef(false)

  const enabled = computed(() => Boolean(state.value?.enabled))
  const revision = computed(() => state.value?.revision ?? 0)
  const activeVersion = computed(() => state.value?.activeVersion ?? null)
  const draft = computed(() => state.value?.draft || { providers: [], models: [], routes: [] })
  const activeConfiguration = computed(() => state.value?.activeConfiguration || null)
  const verified = computed(() => state.value?.verified || {})
  const scenes = computed(() => state.value?.scenes || [])
  const expectedRoles = computed(() => state.value?.expectedRoles || [])

  const diff = computed(() => computeConfigDiff(activeConfiguration.value, draft.value))
  const pendingChangeCount = computed(() => diff.value.summaryLines.length)

  function modelNameById(id) {
    return draft.value.models.find((item) => item.id === id)?.name
      || activeConfiguration.value?.models?.find((item) => item.id === id)?.name
      || id
  }

  function providerOf(model) {
    return draft.value.providers.find((item) => item.id === model?.provider_id) || null
  }

  /** 生产配置里的同 ID 模型（用于「线上使用中 / 有待发布修改」推导） */
  function activeModelById(id) {
    return activeConfiguration.value?.models?.find((item) => item.id === id) || null
  }

  async function refresh() {
    loading.value = true
    try {
      const data = await abortable.createChannel('config').run(`${AI_RUNTIME_BASE}/config`, { skipErrorToast: true })
      if (data) state.value = data
      return data
    } finally {
      loading.value = false
    }
  }

  /** 保存整份草稿配置（乐观锁：revision 不匹配时后端拒绝） */
  async function writeDraft(configuration) {
    const result = await abortable.createChannel('write').run(`${AI_RUNTIME_BASE}/draft`, {
      method: 'PUT',
      body: { revision: revision.value, configuration },
      skipErrorToast: true,
    })
    return result
  }

  return {
    requests: abortable,
    state,
    loading,
    enabled,
    revision,
    activeVersion,
    draft,
    activeConfiguration,
    verified,
    scenes,
    expectedRoles,
    diff,
    pendingChangeCount,
    refresh,
    writeDraft,
    modelNameById,
    providerOf,
    activeModelById,
  }
}
