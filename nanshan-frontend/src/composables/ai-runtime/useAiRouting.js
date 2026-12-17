/**
 * 业务模型分配（场景 → 主备编排）编辑。
 *
 * - 候选资格由后端 Schema 的同一套规则在前端预筛：
 *   模型与服务都启用、能力覆盖场景要求、内部场景仅限内网服务。
 * - targets 顺序即主备顺序：首选 = index 0，后续为备用 1..3；最多 4 个。
 * - 容灾参数（失败阈值 / 冷却 / 失败窗口 / 最小样本 / 失败率 / 恢复次数）在此集中校验边界。
 */

import { ref } from 'vue'
import { cloneDeep } from './cloneHelpers.js'

export const ROUTE_LIMITS = {
  targets: { min: 1, max: 4 },
  failure_threshold: { min: 1, max: 10 },
  cooldown_seconds: { min: 1, max: 300 },
  failure_window: { min: 3, max: 32 },
  minimum_samples: { min: 3, max: 32 },
  failure_rate_threshold: { min: 0, max: 1, exclusiveMin: true },
  recovery_successes: { min: 1, max: 5 },
}

export const DEFAULT_ROUTE = () => ({
  scene: '',
  targets: [],
  parameters: {},
  automatic_failover: true,
  failure_threshold: 3,
  cooldown_seconds: 15,
  failure_window: 8,
  minimum_samples: 5,
  failure_rate_threshold: 0.7,
  recovery_successes: 1,
})

function clampInt(value, limits, fallback) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return fallback
  return Math.min(limits.max, Math.max(limits.min, Math.round(numeric)))
}

export function useAiRouting({ config, actions }) {
  const routing = ref([])

  function syncFromDraft() {
    routing.value = cloneDeep(config.draft.value.routes || [])
  }

  function routeFor(scene) {
    return routing.value.find((item) => item.scene === scene) || null
  }

  /** 场景候选模型：与后端 validate_references 同口径的资格预筛 */
  function eligibleModels(scene) {
    const providers = config.draft.value.providers || []
    return (config.draft.value.models || []).filter((model) => {
      const provider = providers.find((item) => item.id === model.provider_id)
      return Boolean(
        model.enabled
        && provider?.enabled
        && (!scene.internalOnly || provider.boundary === 'internal')
        && (scene.capabilities || []).every((capability) => (model.capabilities || []).includes(capability)),
      )
    })
  }

  function addTarget(sceneCode, modelId) {
    const current = routeFor(sceneCode)
    if (current) {
      if (current.targets.length >= ROUTE_LIMITS.targets.max || current.targets.includes(modelId)) return false
      current.targets.push(modelId)
    } else {
      routing.value.push({ ...DEFAULT_ROUTE(), scene: sceneCode, targets: [modelId] })
    }
    return true
  }

  function moveTarget(sceneCode, index, offset) {
    const route = routeFor(sceneCode)
    if (!route) return
    const next = index + offset
    if (next < 0 || next >= route.targets.length) return
    const [id] = route.targets.splice(index, 1)
    route.targets.splice(next, 0, id)
  }

  function removeTarget(sceneCode, index) {
    const route = routeFor(sceneCode)
    if (!route) return
    route.targets.splice(index, 1)
    if (!route.targets.length) {
      routing.value = routing.value.filter((item) => item.scene !== sceneCode)
    }
  }

  /** 容灾参数边界收敛（minimum_samples 不得超过 failure_window） */
  function normalizeRoute(route) {
    const next = { ...route }
    for (const [field, limits] of Object.entries(ROUTE_LIMITS)) {
      if (field === 'targets' || field === 'failure_rate_threshold') continue
      next[field] = clampInt(next[field], limits, DEFAULT_ROUTE()[field])
    }
    if (next.minimum_samples > next.failure_window) next.minimum_samples = next.failure_window
    const rate = Number(next.failure_rate_threshold)
    next.failure_rate_threshold = Number.isFinite(rate) && rate > 0 && rate <= 1 ? rate : 0.7
    return next
  }

  async function saveRouting() {
    const configuration = cloneDeep(config.draft.value)
    configuration.routes = routing.value.map(normalizeRoute)
    return config.writeDraft(configuration)
  }

  return {
    routing,
    syncFromDraft,
    routeFor,
    eligibleModels,
    addTarget,
    moveTarget,
    removeTarget,
    normalizeRoute,
    saveRouting,
    actions,
  }
}
