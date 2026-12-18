<script setup>
/**
 * 业务策略（Batch D）：场景列表 + 调用链可视化 + 候选排序 + 普通/高级参数。
 * 全部基于真实配置与 useAiRouting 的约束（4 候选上限、边界校验），不伪造实时遥测。
 */
import { computed, onMounted, ref } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiRouting, ROUTE_LIMITS, DEFAULT_ROUTE } from '../../../composables/ai-runtime/useAiRouting'
import { buildRoutingChain } from '../../../utils/ai-runtime/routingChain.js'

const { config, actions } = useAiManagementContext()
const routing = useAiRouting({ config, actions })
const canRoute = computed(() => canAdmin('ai.routing.manage'))
const scenes = computed(() => config.scenes.value || [])
const advancedOpen = ref({})

const modelById = (id) => config.draft.value.models.find((m) => m.id === id) || null
const providerById = (id) => config.draft.value.providers.find((p) => p.id === id) || null
const routeFor = (code) => routing.routing.value.find((r) => r.scene === code) || null
const chainOf = (scene) => buildRoutingChain(scene, routeFor(scene.code), { modelById, providerById })
const candidatesOf = (scene) => routing.eligibleModels(scene).filter((m) => !(routeFor(scene.code)?.targets || []).includes(m.id))
const configStatusOf = (code) => {
  const inDraft = Boolean(routeFor(code))
  const inActive = Boolean(config.activeConfiguration.value?.routes?.find((r) => r.scene === code))
  if (inDraft && inActive) return '已上线'
  if (inDraft && !inActive) return '待发布'
  if (!inDraft && inActive) return '待发布停用'
  return '尚未配置'
}

function addTarget(sceneCode, event) {
  const id = event.target.value
  event.target.value = ''
  if (!id) return
  if (!routing.addTarget(sceneCode, id)) actions.fail(`该场景最多 ${ROUTE_LIMITS.targets.max} 个候选模型`)
}
function onParam(sceneCode, field, rawValue) {
  const route = routeFor(sceneCode)
  if (!route) return
  if (field === 'automatic_failover') { route.automatic_failover = Boolean(rawValue); return }
  const limits = ROUTE_LIMITS[field]
  const numeric = Number(rawValue)
  if (!Number.isFinite(numeric)) return
  let value = limits?.min !== undefined ? Math.min(limits.max, Math.max(limits.min, field === 'failure_rate_threshold' ? numeric : Math.round(numeric))) : numeric
  if (field === 'minimum_samples' && route.failure_window && value > route.failure_window) value = route.failure_window
  route[field] = value
}
function ensureRoute(sceneCode) {
  if (!routeFor(sceneCode)) routing.routing.value.push({ ...DEFAULT_ROUTE(), scene: sceneCode })
}
function saveRouting() {
  return actions.run(async () => {
    if (await routing.saveRouting()) {
      await config.refresh()
      routing.syncFromDraft()
      actions.notify('业务分配草稿已保存')
    }
  })
}

onMounted(() => routing.syncFromDraft())
</script>

<template>
  <section v-if="!canRoute" class="ai-feedback ai-feedback--restricted" role="status">当前账号无权查看或编辑业务策略。</section>
  <template v-else>
    <section class="ai-card">
      <div class="ai-card__head">
        <div><h2 class="ai-card__title">业务策略</h2><p class="ai-card__hint">调用链表示配置的优先级顺序，不代表实时请求已实际经过这些节点。</p></div>
        <button class="aim-btn aim-btn--primary" :disabled="actions.busy.value" @click="saveRouting">保存分配草稿</button>
      </div>
    </section>

    <section v-for="scene in scenes" :key="scene.code" class="ai-card">
      <div class="ai-card__head">
        <div>
          <h3 class="ai-card__title" style="font-size:15px">{{ scene.label }}</h3>
          <p class="ai-card__hint">{{ scene.description || scene.code }}{{ scene.internalOnly ? ' · 仅企业内部服务' : '' }}</p>
        </div>
        <span class="ai-status" :class="configStatusOf(scene.code) === '已上线' ? 'ai-status--success' : 'ai-status--warning'">
          <span class="ai-status__dot" />{{ configStatusOf(scene.code) }}
        </span>
      </div>

      <!-- 调用链：轻量可视化，仅表达配置顺序 -->
      <div class="routing-chain" :aria-label="`${scene.label} 调用链`">
        <template v-for="(node, index) in chainOf(scene).nodes" :key="`${node.kind}-${index}`">
          <span v-if="index" class="routing-chain__arrow" aria-hidden="true">→</span>
          <span class="routing-chain__node" :class="{ 'is-entry': node.kind === 'entry', 'is-primary': node.label === '首选' }">
            <span class="routing-chain__label">{{ node.label }}</span>
            <span class="routing-chain__name">{{ node.name }}</span>
            <span v-if="node.sub" class="routing-chain__sub">{{ node.sub }}</span>
          </span>
        </template>
        <span v-if="!chainOf(scene).configured" class="ai-status ai-status--neutral">尚未分配模型</span>
      </div>

      <div class="ai-toolbar" style="margin-top: 12px">
        <div class="ai-toolbar__group">
          <label class="ai-check" v-if="routeFor(scene.code)">
            <input type="checkbox" :checked="routeFor(scene.code).automatic_failover"
              :disabled="actions.busy.value" @change="onParam(scene.code, 'automatic_failover', $event.target.checked)">故障时自动切换
          </label>
          <select v-if="canRoute" :aria-label="`为${scene.label}添加候选模型`" :value="''"
            :disabled="!routeFor(scene.code) && candidatesOf(scene).length === 0"
            @change="addTarget(scene.code, $event)">
            <option disabled value="">添加候选模型</option>
            <option v-for="model in candidatesOf(scene)" :key="model.id" :value="model.id">{{ model.name }}</option>
          </select>
          <button v-if="!routeFor(scene.code)" class="aim-btn aim-btn--secondary aim-btn--sm" @click="ensureRoute(scene.code)">初始化策略</button>
        </div>
      </div>

      <!-- 候选模型操作列表：上移/下移按钮作为键盘可达的排序方式 -->
      <div v-if="routeFor(scene.code)?.targets?.length" class="ai-table-wrap" style="margin-top: 8px">
        <table class="ai-table" style="font-size:12px">
          <thead><tr><th>优先级</th><th>模型</th><th>服务来源</th><th style="text-align:right">排序</th></tr></thead>
          <tbody>
            <tr v-for="(id, index) in routeFor(scene.code).targets" :key="id" style="height:48px">
              <td>{{ index === 0 ? '首选' : `备用 ${index}` }}</td>
              <td>{{ modelById(id)?.name || id }}</td>
              <td>{{ providerById(modelById(id)?.provider_id)?.name || '—' }}</td>
              <td>
                <div class="ai-table__ops">
                  <button class="aim-btn aim-btn--ghost aim-btn--sm" :disabled="index === 0 || actions.busy.value" :aria-label="`${modelById(id)?.name} 上移`" @click="routing.moveTarget(scene.code, index, -1)">上移</button>
                  <button class="aim-btn aim-btn--ghost aim-btn--sm" :disabled="index === (routeFor(scene.code).targets.length - 1) || actions.busy.value" :aria-label="`${modelById(id)?.name} 下移`" @click="routing.moveTarget(scene.code, index, 1)">下移</button>
                  <button class="aim-btn aim-btn--ghost aim-btn--sm" :disabled="actions.busy.value" @click="routing.removeTarget(scene.code, index)">移除</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <details v-if="routeFor(scene.code)" class="ai-advanced" :open="advancedOpen[scene.code]" @toggle="advancedOpen[scene.code] = $event.target.open">
        <summary>高级容灾参数</summary>
        <div class="ai-failover__grid">
          <label class="ai-field">失败阈值（次）<input type="number" :min="ROUTE_LIMITS.failure_threshold.min" :max="ROUTE_LIMITS.failure_threshold.max" :value="routeFor(scene.code).failure_threshold" @input="onParam(scene.code, 'failure_threshold', $event.target.value)"></label>
          <label class="ai-field">冷却时间（秒）<input type="number" :min="ROUTE_LIMITS.cooldown_seconds.min" :max="ROUTE_LIMITS.cooldown_seconds.max" :value="routeFor(scene.code).cooldown_seconds" @input="onParam(scene.code, 'cooldown_seconds', $event.target.value)"></label>
          <label class="ai-field">失败窗口（次）<input type="number" :min="ROUTE_LIMITS.failure_window.min" :max="ROUTE_LIMITS.failure_window.max" :value="routeFor(scene.code).failure_window" @input="onParam(scene.code, 'failure_window', $event.target.value)"></label>
          <label class="ai-field">最小样本数（次）<input type="number" :min="ROUTE_LIMITS.minimum_samples.min" :max="ROUTE_LIMITS.minimum_samples.max" :value="routeFor(scene.code).minimum_samples" @input="onParam(scene.code, 'minimum_samples', $event.target.value)"></label>
          <label class="ai-field">失败率阈值<input type="number" min="0.05" max="1" step="0.05" :value="routeFor(scene.code).failure_rate_threshold" @input="onParam(scene.code, 'failure_rate_threshold', $event.target.value)"></label>
          <label class="ai-field">恢复成功次数<input type="number" :min="ROUTE_LIMITS.recovery_successes.min" :max="ROUTE_LIMITS.recovery_successes.max" :value="routeFor(scene.code).recovery_successes" @input="onParam(scene.code, 'recovery_successes', $event.target.value)"></label>
        </div>
      </details>
    </section>

    <section v-if="!scenes.length" class="ai-empty"><span class="ai-empty__title">暂无业务场景</span>场景由后端真实配置定义。</section>
  </template>
</template>

<style scoped>
.routing-chain { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.routing-chain__node { display: inline-flex; flex-direction: column; gap: 2px; padding: 8px 12px; border: 1px solid var(--aim-line, #e5eaf0); border-radius: 8px; background: #fff; min-width: 110px; }
.routing-chain__node.is-entry { background: #f5f7fa; }
.routing-chain__node.is-primary { border-color: #0868f5; }
.routing-chain__label { font-size: 11px; color: #64748b; }
.routing-chain__name { font-size: 13px; font-weight: 600; }
.routing-chain__sub { font-size: 11px; color: #94a3b8; }
.routing-chain__arrow { color: #94a3b8; }
.ai-advanced { margin-top: 12px; font-size: 13px; }
.ai-advanced summary { cursor: pointer; color: #64748b; }
.ai-failover__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; margin-top: 10px; }
.ai-field { display: grid; gap: 4px; font-size: 12px; }
.ai-check { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; }
</style>
