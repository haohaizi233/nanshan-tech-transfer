<script setup>
/**
 * 业务模型分配：场景 → 主备编排（首选 + 备用 1..3）+ 容灾策略。
 * 候选资格与后端 Schema 同口径预筛；targets 顺序即主备顺序。
 */
import { computed } from 'vue'
import { ROUTE_LIMITS } from '../../../composables/ai-runtime/useAiRouting.js'

const props = defineProps({
  scenes: { type: Array, default: () => [] },
  routing: { type: Array, default: () => [] },
  models: { type: Array, default: () => [] },
  eligibleModels: { type: Function, required: true },
  modelNameById: { type: Function, required: true },
  busy: { type: Boolean, default: false },
  canManage: { type: Boolean, default: true },
  canRoute: { type: Boolean, default: true },
})

const emit = defineEmits(['add-target', 'move-target', 'remove-target', 'update-route', 'save'])

function routeFor(sceneCode) {
  return props.routing.find((item) => item.scene === sceneCode) || null
}

function onParam(sceneCode, field, rawValue) {
  const route = routeFor(sceneCode)
  if (!route) return
  const limits = ROUTE_LIMITS[field]
  let value = rawValue
  if (field === 'automatic_failover') {
    value = Boolean(rawValue)
  } else {
    const numeric = Number(rawValue)
    if (!Number.isFinite(numeric)) return
    value = limits?.min !== undefined
      ? Math.min(limits.max, Math.max(limits.min, field === 'failure_rate_threshold' ? numeric : Math.round(numeric)))
      : numeric
    if (field === 'minimum_samples' && route.failure_window && value > route.failure_window) value = route.failure_window
    if (field === 'failure_window' && route.minimum_samples && value < route.minimum_samples) {
      emit('update-route', sceneCode, 'minimum_samples', value)
    }
  }
  emit('update-route', sceneCode, field, value)
}

function candidateLabel(model) {
  return model.name
}

const sceneCards = computed(() => props.scenes.map((scene) => {
  const route = routeFor(scene.code)
  const used = route?.targets || []
  return {
    scene,
    route,
    candidates: props.eligibleModels(scene).filter((model) => !used.includes(model.id)),
  }
}))
</script>

<template>
  <section class="panel ai-routing-panel">
    <div class="ai-panel-head">
      <h2>业务模型分配</h2>
      <button v-if="canManage && canRoute" class="primary-btn" :disabled="busy" @click="emit('save')">保存分配草稿</button>
    </div>
    <div class="ai-route-cards">
      <article v-for="card in sceneCards" :key="card.scene.code" class="ai-route-card">
        <h3>{{ card.scene.label }}</h3>
        <p v-if="card.scene.internalOnly" class="muted">仅使用企业内部服务</p>
        <p v-if="!card.route || !card.route.targets.length" class="muted">尚未分配模型</p>
        <ol v-else class="ai-targets">
          <li v-for="(id, index) in card.route.targets" :key="id">
            <span class="ai-targets__name">{{ index === 0 ? '首选' : `备用 ${index}` }} · {{ modelNameById(id) }}</span>
            <span v-if="canManage && canRoute" class="ai-row-ops">
              <button class="link-btn" :disabled="index === 0" @click="emit('move-target', card.scene.code, index, -1)">上移</button>
              <button class="link-btn" :disabled="index + 1 === card.route.targets.length" @click="emit('move-target', card.scene.code, index, 1)">下移</button>
              <button class="link-btn" @click="emit('remove-target', card.scene.code, index)">移除</button>
            </span>
          </li>
        </ol>
        <label v-if="card.route" class="ai-check">
          <input type="checkbox" :checked="card.route.automatic_failover" :disabled="!canManage || !canRoute"
            @change="onParam(card.scene.code, 'automatic_failover', $event.target.checked)">故障时自动切换
        </label>
        <select v-if="canManage && canRoute" aria-label="添加候选模型" value=""
          :disabled="(card.route?.targets.length || 0) >= ROUTE_LIMITS.targets.max"
          @change="emit('add-target', card.scene.code, $event.target.value); $event.target.value = ''">
          <option disabled value="">添加候选模型</option>
          <option v-for="model in card.candidates" :key="model.id" :value="model.id">{{ candidateLabel(model) }}</option>
        </select>
        <details v-if="card.route" class="ai-failover">
          <summary>容灾策略</summary>
          <div class="ai-failover__grid">
            <label class="ai-field">失败阈值（次）
              <input type="number" :min="ROUTE_LIMITS.failure_threshold.min" :max="ROUTE_LIMITS.failure_threshold.max"
                :value="card.route.failure_threshold" @input="onParam(card.scene.code, 'failure_threshold', $event.target.value)">
            </label>
            <label class="ai-field">冷却时间（秒）
              <input type="number" :min="ROUTE_LIMITS.cooldown_seconds.min" :max="ROUTE_LIMITS.cooldown_seconds.max"
                :value="card.route.cooldown_seconds" @input="onParam(card.scene.code, 'cooldown_seconds', $event.target.value)">
            </label>
            <label class="ai-field">失败窗口（次）
              <input type="number" :min="ROUTE_LIMITS.failure_window.min" :max="ROUTE_LIMITS.failure_window.max"
                :value="card.route.failure_window" @input="onParam(card.scene.code, 'failure_window', $event.target.value)">
            </label>
            <label class="ai-field">最小样本数（次）
              <input type="number" :min="ROUTE_LIMITS.minimum_samples.min" :max="ROUTE_LIMITS.minimum_samples.max"
                :value="card.route.minimum_samples" @input="onParam(card.scene.code, 'minimum_samples', $event.target.value)">
            </label>
            <label class="ai-field">失败率阈值
              <input type="number" min="0.05" max="1" step="0.05"
                :value="card.route.failure_rate_threshold" @input="onParam(card.scene.code, 'failure_rate_threshold', $event.target.value)">
            </label>
            <label class="ai-field">恢复所需成功次数（次）
              <input type="number" :min="ROUTE_LIMITS.recovery_successes.min" :max="ROUTE_LIMITS.recovery_successes.max"
                :value="card.route.recovery_successes" @input="onParam(card.scene.code, 'recovery_successes', $event.target.value)">
            </label>
          </div>
        </details>
      </article>
    </div>
  </section>
</template>

<style scoped>
.ai-routing-panel { display: grid; gap: var(--admin-space-3); }
.ai-panel-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--admin-space-2); }
.ai-panel-head h2 { margin: 0; font-size: 17px; }
.ai-route-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: var(--admin-space-3); }
.ai-route-card {
  border: 1px solid var(--admin-border); border-radius: 12px; padding: var(--admin-space-3);
  background: var(--admin-surface-solid); display: grid; gap: var(--admin-space-2); align-content: start;
}
.ai-route-card h3 { margin: 0; font-size: 15px; }
.ai-targets { margin: 0; padding-left: 18px; display: grid; gap: var(--admin-space-1); font-size: 13px; }
.ai-targets li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--admin-space-2); }
.ai-targets__name { min-width: 0; }
.ai-row-ops { display: inline-flex; gap: var(--admin-space-1); }
.ai-check { display: flex; gap: var(--admin-space-2); align-items: center; font-size: 13px; }
.ai-failover summary { cursor: pointer; font-size: 13px; color: var(--admin-muted); }
.ai-failover__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: var(--admin-space-2); margin-top: var(--admin-space-2); }
.ai-field { display: grid; gap: var(--admin-space-1); font-size: 12px; }
.muted { color: var(--admin-muted); font-size: 13px; margin: 0; }
.link-btn { color: var(--admin-primary-solid); border: 0; background: transparent; cursor: pointer; padding: 2px 4px; font-size: 12px; }
.link-btn:disabled { opacity: .5; cursor: default; }
select, input[type=number] {
  border: 1px solid var(--admin-border); border-radius: 8px; padding: 5px 8px; background: var(--admin-surface-solid); color: inherit;
}
</style>
