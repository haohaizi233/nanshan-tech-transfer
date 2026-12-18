<script setup>
/**
 * 模型管理（Batch B）：结构化表格 + 真实运行概览 + 搜索/筛选 + 编辑 Drawer。
 * 数据全部来自共享 config（草稿）；运行状态只来自 health 真实采集；
 * 三维状态通过 resolveModelPresentationState 映射为「主状态 + 次级说明」，不堆叠标签。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { canAdmin } from '../../../utils/adminAccess'
import { cloneDeep } from '../../../composables/ai-runtime/cloneHelpers.js'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiModelRegistry } from '../../../composables/ai-runtime/useAiModelRegistry'
import { useAiRuntimeHealth } from '../../../composables/ai-runtime/useAiRuntimeHealth'
import { useAiCredentials } from '../../../composables/ai-runtime/useAiCredentials'
import { resolveModelPresentationState, deriveOverview } from '../../../utils/ai-runtime/modelPresentation.js'
import { RUNTIME_STATUS } from '../../../utils/ai-runtime/modelStatus.js'
import AiModelDrawer from '../../../components/admin/ai-runtime/AiModelDrawer.vue'

const route = useRoute()
const router = useRouter()
const { config, actions } = useAiManagementContext()
const canModelManage = computed(() => canAdmin('ai.model.manage'))
const canModelTest = computed(() => canAdmin('ai.model.test'))
const canHealthRead = computed(() => canAdmin('ai.model.monitor') || canAdmin('ai.health.read'))
const canCredential = computed(() => canAdmin('ai.credential.manage'))

const registry = useAiModelRegistry({ config, actions })
const health = useAiRuntimeHealth({ config })
const credentials = useAiCredentials({ config, actions })

const filter = ref('')
const sourceFilter = ref('')
const runtimeFilter = ref('')
const drawerOpen = ref(false)
const editingModel = ref(null)

const providerName = (id) => config.draft.value.providers.find((p) => p.id === id)?.name || '未指定服务'
const providerById = (id) => config.draft.value.providers.find((p) => p.id === id) || null
const statusOf = (model) => registry.modelStatus(model, (id) => health.rowFor(id))
const activeInUse = (model) => Boolean(config.activeModelById(model.id))
const presentationOf = (model) => resolveModelPresentationState(statusOf(model), { activeInUse: activeInUse(model) })

const rows = computed(() => registry.models.value.filter((model) => {
  const q = filter.value.trim().toLowerCase()
  if (q && ![model.name, model.upstream_id, model.provider_id, providerName(model.provider_id)]
    .some((v) => String(v || '').toLowerCase().includes(q))) return false
  if (sourceFilter.value && model.provider_id !== sourceFilter.value) return false
  if (runtimeFilter.value) {
    const key = statusOf(model).runtime.key
    if (runtimeFilter.value === 'healthy' && key !== RUNTIME_STATUS.HEALTHY) return false
    if (runtimeFilter.value === 'uncollected' && key !== RUNTIME_STATUS.NOT_COLLECTED) return false
    if (runtimeFilter.value === 'attention' && [RUNTIME_STATUS.HEALTHY, RUNTIME_STATUS.NOT_COLLECTED].includes(key)) return false
  }
  return true
}))
const overview = computed(() => deriveOverview(registry.models.value, statusOf))

function openCreate() {
  editingModel.value = null
  drawerOpen.value = true
  router.replace({ name: 'ai-manage-models', query: { create: '1' } })
}
function openEdit(model) {
  editingModel.value = cloneDeep(model)
  drawerOpen.value = true
  router.replace({ name: 'ai-manage-models', query: { edit: model.id } })
}
function closeDrawer() {
  drawerOpen.value = false
  editingModel.value = null
  if (route.query.create || route.query.edit) router.replace({ name: 'ai-manage-models' })
}
function saveModel(value) {
  return actions.run(async () => {
    if (await registry.saveModel(value)) {
      closeDrawer()
      await config.refresh()
      actions.notify('已保存模型草稿；检测通过后可随配置发布')
    }
  })
}
function discoverModels(providerId, credentialId) {
  return registry.discoverModels(providerId, credentialId).catch(() => {
    actions.fail('暂时无法获取模型列表，可手动填写')
    return []
  })
}

// 支持直接访问 / 书签：?create=1 / ?edit=<id>
watch(() => [route.query.create, route.query.edit], ([create, edit]) => {
  if (!canModelManage.value) return // 无权限时禁止通过 URL 打开编辑 Drawer
  if (create === '1' && !drawerOpen.value) openCreate()
  else if (typeof edit === 'string' && edit && !drawerOpen.value) {
    const model = registry.models.value.find((m) => m.id === edit)
    if (model) openEdit(model)
  } else if (!create && !edit && drawerOpen.value) closeDrawer()
}, { immediate: true })

onMounted(() => { if (canHealthRead.value) health.loadRealtime() })
onBeforeUnmount(() => health.dispose())
</script>

<template>
    <section class="ai-card">
      <div class="ai-card__head">
        <div><h2 class="ai-card__title">运行概览</h2><p class="ai-card__hint">指标来自真实配置与实时采集；未采集不计入运行正常。</p></div>
      </div>
      <div class="ai-metrics">
        <div class="ai-metric"><div class="ai-metric__label">已接入模型</div><div class="ai-metric__value">{{ overview.modelCount }}</div><div class="ai-metric__note">草稿配置</div></div>
        <div class="ai-metric"><div class="ai-metric__label">服务连接</div><div class="ai-metric__value">{{ config.draft.value.providers.length }}</div></div>
        <div class="ai-metric">
          <div class="ai-metric__label">运行正常</div>
          <div class="ai-metric__value">{{ canHealthRead ? overview.healthy : '无权查看' }}</div>
          <div v-if="canHealthRead && overview.uncollected" class="ai-metric__note">{{ overview.uncollected }} 个未采集</div>
        </div>
        <div class="ai-metric"><div class="ai-metric__label">当前线上版本</div><div class="ai-metric__value">{{ config.activeVersion.value ?? '—' }}</div></div>
      </div>
    </section>

    <section class="ai-card">
      <div v-if="!canModelManage" class="ai-feedback ai-feedback--restricted" style="margin-bottom: 8px" role="status">当前账号无权管理模型配置，以下为只读列表。</div>
      <div class="ai-toolbar">
        <div class="ai-card__head" style="margin: 0"><h2 class="ai-card__title">模型列表</h2></div>
        <div class="ai-toolbar__group">
          <input v-model="filter" type="search" aria-label="搜索模型" placeholder="搜索模型 / 服务 / 上游标识">
          <select v-model="sourceFilter" aria-label="服务来源筛选">
            <option value="">全部服务</option>
            <option v-for="p in config.draft.value.providers" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
          <select v-model="runtimeFilter" aria-label="运行状态筛选">
            <option value="">全部状态</option>
            <option value="healthy">运行正常</option>
            <option value="uncollected">未采集</option>
            <option value="attention">需关注</option>
          </select>
          <button v-if="canModelManage" class="aim-btn aim-btn--primary" @click="openCreate">添加模型</button>
        </div>
      </div>
      <div class="ai-table-wrap">
        <table class="ai-table">
          <thead><tr><th>模型名称</th><th>服务来源</th><th>运行状态</th><th>配置状态</th><th>访问密钥</th><th style="text-align:right">操作</th></tr></thead>
          <tbody>
            <tr v-for="model in rows" :key="model.id">
              <td><span class="ai-table__name">{{ model.name }}</span><span class="ai-table__sub" :title="model.upstream_id">{{ model.upstream_id }}</span></td>
              <td><span class="ai-table__name">{{ providerName(model.provider_id) }}</span><span class="ai-table__sub">{{ providerById(model.provider_id)?.boundary === 'internal' ? '企业内部服务' : '已批准外部服务' }}</span></td>
              <td>
                <span class="ai-status" :class="`ai-status--${presentationOf(model).tone}`">
                  <span class="ai-status__dot" />{{ presentationOf(model).label }}
                </span>
                <span v-if="presentationOf(model).secondary" class="ai-status__secondary">{{ presentationOf(model).secondary }}</span>
              </td>
              <td>{{ presentationOf(model).configLabel }}</td>
              <td class="ai-table__num">{{ model.credential_ids.length }} 把</td>
              <td>
                <div class="ai-table__ops">
                  <button v-if="canModelManage" class="aim-btn aim-btn--ghost aim-btn--sm" @click="openEdit(model)">编辑</button>
                  <button v-if="canModelTest && model.kind === 'generation'" class="aim-btn aim-btn--ghost aim-btn--sm"
                    :disabled="actions.isBusy(`model:probe:${model.id}`)" :aria-busy="actions.isBusy(`model:probe:${model.id}`)"
                    @click="actions.runKey(`model:probe:${model.id}`, async () => { const r = await registry.probeModel(model); if (r) { await config.refresh(); actions.notify(r.ok ? '模型检测通过' : '模型检测未通过') } })">
                    {{ actions.isBusy(`model:probe:${model.id}`) ? '检测中…' : '检测' }}
                  </button>
                </div>
              </td>
            </tr>
            <tr v-if="!rows.length"><td colspan="6"><div class="ai-empty"><span class="ai-empty__title">没有匹配的模型</span>调整搜索/筛选条件，或先添加服务连接与访问密钥。</div></td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <AiModelDrawer
      v-if="drawerOpen"
      :model-value="editingModel"
      :providers="config.draft.value.providers"
      :credentials="credentials.credentials.value"
      :create-model-draft="registry.createModelDraft"
      :discover-models="discoverModels"
      :probe-model="registry.probeModel"
      :busy="actions.busy.value"
      @save="saveModel"
      @cancel="closeDrawer"
    />
</template>
