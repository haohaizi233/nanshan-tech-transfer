<script setup>
/**
 * 配置发布与版本记录（Batch E）：真实 diff 摘要 + 发布确认 + 版本表格 + 回滚 + 实例同步三态。
 * 复用 configDiff / useAiRuntimePublish；HTTP 成功不等于全部实例生效。
 */
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiRuntimeHealth } from '../../../composables/ai-runtime/useAiRuntimeHealth'
import { resolvePublishPhases, summarizeInstances } from '../../../utils/ai-runtime/releasePresentation.js'

const { config, publish, actions, canPublish, canRollback, canHealth } = useAiManagementContext()
const health = useAiRuntimeHealth({ config })
const diff = computed(() => config.diff.value)
const versions = computed(() => publish.versions.value || [])
const instances = computed(() => publish.instances.value || [])
const online = computed(() => publish.online.value || [])
const applied = computed(() => publish.applied.value || [])
const lastResult = ref(null)

const phases = computed(() => resolvePublishPhases(lastResult.value, {
  online: online.value, applied: applied.value, hasChanges: diff.value.hasChanges,
}))
const instanceRows = computed(() => summarizeInstances(instances.value))
const formatTime = (value) => value ? new Date(value).toLocaleString() : '—'

// 检测未通过的模型（真实状态派生，作为发布确认提示）
const untestedModels = computed(() => {
  if (!canHealth.value) return []
  return config.draft.value.models.filter((m) => {
    const verified = config.verified.value?.[m.id]
    return !verified?.fingerprint
  }).map((m) => m.name)
})

const confirmOpen = ref(false)
const rollbackTarget = ref(null)

function openPublish() { if (diff.value.hasChanges) confirmOpen.value = true }
function doPublish() {
  confirmOpen.value = false
  return actions.run(async () => {
    const result = await publish.publishDraft()
    lastResult.value = result || null
    if (result) actions.notify(`已发布版本 ${result.version}；实例生效状态见下表`)
  })
}
function doRollback() {
  const version = rollbackTarget.value
  rollbackTarget.value = null
  return actions.run(async () => {
    const result = await publish.rollbackTo(version)
    lastResult.value = result || null
    if (result) actions.notify(`已回滚发布为版本 ${result.version}`)
  })
}

onMounted(() => {
  publish.loadVersions()
  if (canHealth.value) { publish.loadInstances(); health.loadRealtime() }
})
onBeforeUnmount(() => { publish.dispose(); health.dispose() })
</script>

<template>
  <section class="ai-card">
    <div class="ai-card__head">
      <div><h2 class="ai-card__title">配置发布</h2><p class="ai-card__hint">线上版本 {{ config.activeVersion.value ?? '尚未发布' }} · 草稿修订 {{ config.revision.value }}</p></div>
      <button v-if="canPublish && diff.hasChanges" class="aim-btn aim-btn--primary" :disabled="actions.busy.value" @click="openPublish">查看变更并发布</button>
    </div>
    <div v-if="diff.hasChanges" class="ai-feedback ai-feedback--info">
      {{ diff.summaryLines.length }} 项待发布变更；发布后在线实例热加载生效。
    </div>
    <div v-else class="ai-empty">草稿与线上一致，暂无待发布变更。</div>

    <div v-if="diff.hasChanges" class="ai-diff" style="margin-top:12px">
      <h3 style="font-size:14px;margin:0 0 8px">变更摘要（来自完整配置差异）</h3>
      <ul style="list-style:none;margin:0;padding:0;display:grid;gap:6px;font-size:13px">
        <li v-for="(line, index) in diff.summaryLines" :key="index">· {{ line }}</li>
      </ul>
    </div>
  </section>

  <section class="ai-card">
    <div class="ai-card__head"><h2 class="ai-card__title">实例同步状态</h2></div>
    <div v-if="!instances.length" class="ai-empty">暂无实例上报；无法确认实例是否已应用配置。</div>
    <template v-else>
      <div class="ai-metrics">
        <div class="ai-metric"><div class="ai-metric__label">在线实例</div><div class="ai-metric__value">{{ phases.onlineCount }}</div></div>
        <div class="ai-metric"><div class="ai-metric__label">已生效</div><div class="ai-metric__value">{{ phases.appliedCount }}</div></div>
        <div class="ai-metric"><div class="ai-metric__label">同步中</div><div class="ai-metric__value">{{ phases.pendingCount }}</div></div>
        <div class="ai-metric"><div class="ai-metric__label">加载异常</div><div class="ai-metric__value" :style="phases.failedCount ? 'color:var(--aim-danger)' : ''">{{ phases.failedCount }}</div></div>
      </div>
      <p class="ai-card__hint" style="margin-top:12px">{{ phases.summary }}</p>
      <div class="ai-table-wrap" style="margin-top:8px">
        <table class="ai-table">
          <thead><tr><th>实例角色</th><th>PID</th><th>状态</th><th>详情</th></tr></thead>
          <tbody>
            <tr v-for="row in instanceRows" :key="`${row.role}-${row.pid}`">
              <td>{{ row.role }}</td><td class="ai-table__num">{{ row.pid ?? '—' }}</td>
              <td><span class="ai-status" :class="row.state === 'applied' ? 'ai-status--success' : row.state === 'error' ? 'ai-status--danger' : 'ai-status--neutral'"><span class="ai-status__dot" />{{ row.state === 'applied' ? '已生效' : row.state === 'error' ? '加载异常' : row.state === 'syncing' ? '同步中' : '离线' }}</span></td>
              <td class="ai-card__hint">{{ row.detail }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>

  <section class="ai-card">
    <div class="ai-card__head"><h2 class="ai-card__title">发布历史</h2></div>
    <div class="ai-table-wrap">
      <table class="ai-table">
        <thead><tr><th>版本</th><th>发布时间</th><th>状态</th><th style="text-align:right">操作</th></tr></thead>
        <tbody>
          <tr v-for="version in versions" :key="version.id">
            <td class="ai-table__num">{{ version.id }}</td>
            <td>{{ formatTime(version.published_at) }}</td>
            <td>{{ version.id === config.activeVersion.value ? '当前生效' : '历史版本' }}</td>
            <td><div class="ai-table__ops">
              <button v-if="canRollback && version.id !== config.activeVersion.value" class="aim-btn aim-btn--ghost aim-btn--sm" :disabled="actions.busy.value" @click="rollbackTarget = version">回滚至此版本</button>
              <span v-else-if="version.id === config.activeVersion.value" class="ai-card__hint">当前生效</span>
            </div></td>
          </tr>
          <tr v-if="!versions.length"><td colspan="4"><div class="ai-empty">暂无发布记录。</div></td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <!-- 发布确认：真实差异摘要 + 规则提示 -->
  <div v-if="confirmOpen" class="ai-drawer-backdrop" @mousedown.self="confirmOpen = false">
    <section class="ai-drawer" style="width:min(520px,100vw)" role="dialog" aria-modal="true" aria-label="发布确认">
      <header class="ai-drawer__head"><h2>确认发布配置</h2><button class="aim-btn aim-btn--ghost aim-btn--sm" @click="confirmOpen = false">关闭</button></header>
      <div class="ai-drawer__body">
        <p class="ai-feedback ai-feedback--info">以下变更将影响线上服务，发布后所有在线实例热加载新配置。</p>
        <h3 style="font-size:14px;margin:16px 0 8px">本次发布内容（{{ diff.summaryLines.length }} 项）</h3>
        <ul style="list-style:none;margin:0;padding:0;display:grid;gap:6px;font-size:13px">
          <li v-for="(line, index) in diff.summaryLines" :key="index">· {{ line }}</li>
        </ul>
        <p v-if="untestedModels.length" class="ai-feedback ai-feedback--error" style="margin-top:12px">
          以下模型尚未检测通过：{{ untestedModels.join('、') }}。请确认是否继续发布。
        </p>
        <p class="ai-card__hint" style="margin-top:12px">发布需验证身份；请求成功不代表所有实例已生效，请随后查看实例同步状态。</p>
      </div>
      <footer class="ai-drawer__foot">
        <span class="ai-card__hint">草稿与生产严格隔离。</span>
        <span class="ai-drawer__foot-ops">
          <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="confirmOpen = false">取消</button>
          <button class="aim-btn aim-btn--primary aim-btn--sm" :disabled="actions.busy.value" @click="doPublish">验证身份并发布</button>
        </span>
      </footer>
    </section>
  </div>

  <!-- 回滚确认 -->
  <div v-if="rollbackTarget" class="ai-drawer-backdrop" @mousedown.self="rollbackTarget = null">
    <section class="ai-drawer" style="width:min(460px,100vw)" role="alertdialog" aria-modal="true" aria-label="回滚确认">
      <header class="ai-drawer__head"><h2>回滚至版本 {{ rollbackTarget.id }}</h2><button class="aim-btn aim-btn--ghost aim-btn--sm" @click="rollbackTarget = null">关闭</button></header>
      <div class="ai-drawer__body">
        <p class="ai-feedback ai-feedback--info">回滚会生成一个新的发布版本；当前草稿将被该版本内容覆盖。</p>
        <p class="ai-card__hint">回滚需验证身份，并沿用现有 RBAC 与业务校验。</p>
      </div>
      <footer class="ai-drawer__foot">
        <span class="ai-card__hint">此操作影响线上配置。</span>
        <span class="ai-drawer__foot-ops">
          <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="rollbackTarget = null">取消</button>
          <button class="aim-btn aim-btn--danger aim-btn--sm" :disabled="actions.busy.value" @click="doRollback">验证身份并回滚</button>
        </span>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.ai-diff { padding: 14px 16px; border: 1px solid var(--aim-line, #e5eaf0); border-radius: 10px; background: #f8fafc; }
</style>
