<script setup>
/**
 * AI 服务管理编排层（模型管理 / 服务策略两个入口共用）。
 *
 * 生产与草稿严格分离：
 *   生产 = activeConfiguration（已发布版本的安全投影），只读展示；
 *   草稿 = draft（编辑与保存都在草稿上），发布后才影响线上。
 * 模型列表展示三维状态：配置状态 / 验证状态 / 实际运行状态（语义互不替代）。
 */
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useAbortable } from '../../../api/useAbortable'
import { canAdmin } from '../../../utils/adminAccess'
import { useAiActionState } from '../../../composables/ai-runtime/useAiActionState'
import { useAiRuntimeConfig } from '../../../composables/ai-runtime/useAiRuntimeConfig'
import { useAiModelRegistry } from '../../../composables/ai-runtime/useAiModelRegistry'
import { useAiCredentials } from '../../../composables/ai-runtime/useAiCredentials'
import { useAiRouting } from '../../../composables/ai-runtime/useAiRouting'
import { useAiRuntimePublish } from '../../../composables/ai-runtime/useAiRuntimePublish'
import { useAiRuntimeHealth } from '../../../composables/ai-runtime/useAiRuntimeHealth'
import { cloneDeep } from '../../../composables/ai-runtime/cloneHelpers.js'
import { errorMeta } from '../../../utils/ai-runtime/runtimeErrorMessages.js'
import AiModelWizard from '../../../components/admin/ai-runtime/AiModelWizard.vue'
import AiModelStatusBadges from '../../../components/admin/ai-runtime/AiModelStatusBadges.vue'
import AiStatusChip from '../../../components/admin/ai-runtime/AiStatusChip.vue'
import AiProviderPanel from '../../../components/admin/ai-runtime/AiProviderPanel.vue'
import AiRoutingPanel from '../../../components/admin/ai-runtime/AiRoutingPanel.vue'
import AiPublishPanel from '../../../components/admin/ai-runtime/AiPublishPanel.vue'

const props = defineProps({ mode: { type: String, required: true } })

const requests = useAbortable({ abortOnDeactivate: true })
const actions = useAiActionState()
const config = useAiRuntimeConfig({ requests })
const registry = useAiModelRegistry({ config, actions })
const credentials = useAiCredentials({ config, actions })
const routing = useAiRouting({ config, actions })
const publish = useAiRuntimePublish({ config, actions, requests })
const health = useAiRuntimeHealth({ config })

const filter = ref('')
const wizardOpen = ref(false)
const editingModel = shallowRef(null)

const canModelManage = computed(() => canAdmin('ai.model.manage'))
const canModelTest = computed(() => canAdmin('ai.model.test'))
const canCredentialManage = computed(() => canAdmin('ai.credential.manage'))
const canRoutingManage = computed(() => canAdmin('ai.routing.manage'))
const canPublish = computed(() => canAdmin('ai.runtime.publish'))
const canRollback = computed(() => canAdmin('ai.runtime.rollback'))
const canHealthRead = computed(() => canAdmin('ai.health.read'))

const shownModels = computed(() => {
  const query = filter.value.trim().toLowerCase()
  return registry.models.value.filter((model) =>
    [model.name, model.upstream_id, model.provider_id].some((item) => String(item || '').toLowerCase().includes(query)))
})

/** 每个模型的三维状态（运行状态取实时采集） */
function statusOf(model) {
  return registry.modelStatus(model, (id) => health.rowFor(id))
}

function productionNote(model) {
  const active = config.activeModelById(model.id)
  if (!active) return { text: '尚未发布到线上', tone: 'neutral' }
  if (!model.enabled && active.enabled) return { text: '线上仍在使用（待发布停用）', tone: 'warning' }
  return { text: '', tone: 'neutral' }
}

function openWizard(model = null) {
  editingModel.value = model ? cloneDeep(model) : null
  wizardOpen.value = true
}

function closeWizard() {
  wizardOpen.value = false
  editingModel.value = null
}

async function loadAll() {
  const data = await config.refresh()
  if (!data) return
  routing.syncFromDraft()
  if (!data.enabled) return
  const loads = []
  if (props.mode === 'models' && canCredentialManage.value) loads.push(credentials.load())
  if (props.mode === 'policy') {
    loads.push(publish.loadVersions())
    if (canHealthRead.value) loads.push(publish.loadInstances())
  }
  if (props.mode === 'models' && canHealthRead.value) loads.push(health.loadRealtime())
  await Promise.all(loads)
}

function saveModel(value) {
  return actions.run(async () => {
    if (await registry.saveModel(value)) {
      closeWizard()
      await config.refresh()
      routing.syncFromDraft()
      actions.notify('已保存模型草稿；检测通过后可随配置发布')
    }
  })
}

function probeModel(model) {
  return actions.run(async () => {
    const result = await registry.probeModel(model)
    if (!result) return null
    await config.refresh()
    if (result.ok) {
      actions.notify('模型检测通过')
    } else {
      actions.fail(`模型检测未通过：${errorMeta(result.category).summary}`)
    }
    return result
  }) || null
}

function discoverModels(providerId, credentialId) {
  return registry.discoverModels(providerId, credentialId).catch(() => {
    actions.fail('暂时无法获取模型列表，可手动填写')
    return []
  })
}

function saveProvider(value, existing) {
  return actions.run(async () => {
    const configuration = cloneDeep(config.draft.value)
    if (!existing && configuration.providers.some((item) => item.id === value.id)) {
      throw new Error('此服务标识已存在')
    }
    configuration.providers = [...configuration.providers.filter((item) => item.id !== value.id), value]
    if (await config.writeDraft(configuration)) {
      await config.refresh()
      routing.syncFromDraft()
      actions.notify('已保存服务草稿')
    }
  })
}

function addCredential({ providerId, previousId, secret }) {
  return actions.run(async () => {
    if (await credentials.createCredential({ providerId, previousId, secret })) {
      await credentials.load()
      actions.notify('密钥已保存。可在模型设置中选择该密钥，检测通过后发布。')
    }
  })
}

function revokeCredential(row) {
  return actions.run(async () => {
    if (await credentials.revokeCredential(row)) {
      await credentials.load()
      actions.notify('访问密钥已撤销')
    }
  })
}

function addTarget(sceneCode, modelId) {
  if (!modelId) return
  if (!routing.addTarget(sceneCode, modelId)) actions.fail('该场景最多 4 个候选模型')
}

function updateRoute(sceneCode, field, value) {
  const route = routing.routeFor(sceneCode)
  if (route) route[field] = value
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

function doPublish() {
  return actions.run(async () => {
    const result = await publish.publishDraft()
    if (result) actions.notify(`已发布版本 ${result.version}`)
  })
}

function doRollback(version) {
  return actions.run(async () => {
    const result = await publish.rollbackTo(version)
    if (result) actions.notify(`已回滚发布为版本 ${result.version}`)
  })
}

watch(() => props.mode, () => {
  if (config.state.value) loadAll()
})

onMounted(() => actions.run(loadAll))
onBeforeUnmount(() => {
  actions.dispose()
  credentials.dispose()
  publish.dispose()
  health.dispose()
})
</script>

<template>
  <div class="ai-governance">
    <div v-if="actions.error.value" class="panel ai-alert is-error" role="alert">
      {{ actions.error.value }}
      <button class="default-btn" @click="actions.run(loadAll)">刷新</button>
    </div>
    <p v-if="actions.message.value" class="panel ai-alert" role="status">{{ actions.message.value }}</p>
    <p v-if="!config.state.value && actions.busy.value" role="status">正在读取配置…</p>
    <p v-else-if="config.state.value && !config.enabled.value" class="panel">当前环境尚未启用模型治理。</p>

    <template v-else-if="config.enabled.value">
      <!-- 生产 / 草稿分离的状态条 -->
      <header class="panel ai-state-bar">
        <div class="ai-state-bar__item">
          <span class="ai-state-bar__label">生产版本</span>
          <strong>{{ config.activeVersion.value ?? '尚未发布' }}</strong>
        </div>
        <div class="ai-state-bar__item">
          <span class="ai-state-bar__label">草稿修订</span>
          <strong>{{ config.revision.value }}</strong>
        </div>
        <div class="ai-state-bar__item">
          <span class="ai-state-bar__label">待发布变更</span>
          <AiStatusChip
            :label="config.pendingChangeCount.value ? `${config.pendingChangeCount.value} 项` : '无'"
            :tone="config.pendingChangeCount.value ? 'warning' : 'success'"
          />
        </div>
        <p class="ai-state-bar__hint">编辑只影响草稿；发布后所有在线实例热加载生效。</p>
      </header>

      <!-- 模型管理 -->
      <template v-if="mode === 'models'">
        <section class="panel">
          <div class="ai-panel-head">
            <h2>模型管理</h2>
            <div class="ai-row-ops">
              <input v-model="filter" type="search" aria-label="搜索模型" placeholder="搜索模型">
              <button v-if="canModelManage" class="primary-btn" :disabled="actions.busy.value" @click="openWizard()">添加模型</button>
            </div>
          </div>
          <p v-if="!shownModels.length" class="muted">
            没有匹配的模型。添加模型前，请先保存服务连接并登记访问密钥。
          </p>
          <div v-else class="ai-model-cards">
            <article v-for="model in shownModels" :key="model.id" class="ai-model-card">
              <div class="ai-panel-head">
                <h3>{{ model.name }}</h3>
                <AiStatusChip v-if="productionNote(model).text" :label="productionNote(model).text" :tone="productionNote(model).tone" />
                <AiStatusChip v-else :label="model.enabled ? '草稿已启用' : '草稿已停用'" :tone="model.enabled ? 'success' : 'neutral'" />
              </div>
              <p class="ai-model-card__meta">
                {{ config.draft.value.providers.find(provider => provider.id === model.provider_id)?.name || '未指定服务' }}
                · {{ model.upstream_id }}
              </p>
              <AiModelStatusBadges :status="statusOf(model)" />
              <p class="muted">
                {{ model.credential_ids.length ? `已绑定 ${model.credential_ids.length} 把密钥` : '待选择访问密钥' }}
              </p>
              <div class="ai-row-ops">
                <button v-if="canModelManage" class="default-btn" :disabled="actions.busy.value" @click="openWizard(model)">编辑设置</button>
                <button v-if="canModelTest && model.kind === 'generation'" class="default-btn" :disabled="actions.busy.value"
                  @click="probeModel(model)">检测模型</button>
              </div>
            </article>
          </div>
        </section>

        <AiModelWizard
          v-if="wizardOpen"
          :model-value="editingModel"
          :providers="config.draft.value.providers"
          :credentials="credentials.credentials.value"
          :create-model-draft="registry.createModelDraft"
          :discover-models="discoverModels"
          :probe-model="probeModel"
          :busy="actions.busy.value"
          @save="saveModel"
          @cancel="closeWizard"
          @message="actions.notify"
        />

        <AiProviderPanel
          :providers="config.draft.value.providers"
          :credentials="credentials.credentials.value"
          :busy="actions.busy.value"
          :can-manage="canModelManage"
          :can-credential="canCredentialManage"
          @save-provider="saveProvider"
          @add-credential="addCredential"
          @revoke-credential="revokeCredential"
        />
        <p class="muted">当前语义检索 {{ config.state.value.embedding?.model }} · {{ config.state.value.embedding?.dimensions }} 维</p>
      </template>

      <!-- 服务策略 -->
      <template v-else-if="mode === 'policy'">
        <AiRoutingPanel
          :scenes="config.scenes.value"
          :routing="routing.routing.value"
          :models="registry.models.value"
          :eligible-models="routing.eligibleModels"
          :model-name-by-id="config.modelNameById"
          :busy="actions.busy.value"
          :can-manage="canModelManage"
          :can-route="canRoutingManage"
          @add-target="addTarget"
          @move-target="routing.moveTarget"
          @remove-target="routing.removeTarget"
          @update-route="updateRoute"
          @save="saveRouting"
        />
        <AiPublishPanel
          :diff="config.diff.value"
          :active-version="config.activeVersion.value"
          :revision="config.revision.value"
          :versions="publish.versions.value"
          :instances="publish.instances.value"
          :online="publish.online.value"
          :applied="publish.applied.value"
          :busy="actions.busy.value"
          :can-publish="canPublish"
          :can-rollback="canRollback"
          :can-health="canHealthRead"
          @publish="doPublish"
          @rollback="doRollback"
        />
      </template>
    </template>
  </div>
</template>

<style scoped>
.ai-governance { display: grid; gap: var(--admin-space-3); }
.panel {
  background: var(--admin-surface); border: 1px solid var(--admin-border); border-radius: 12px;
  padding: var(--admin-space-4);
}
.ai-alert { margin: 0; font-size: 13px; }
.ai-alert.is-error { color: var(--admin-danger-solid); background: var(--admin-danger-soft); display: flex; gap: var(--admin-space-2); align-items: center; }
.ai-state-bar {
  display: flex; flex-wrap: wrap; align-items: center; gap: var(--admin-space-4);
}
.ai-state-bar__item { display: grid; gap: 2px; }
.ai-state-bar__label { font-size: 12px; color: var(--admin-muted); }
.ai-state-bar__hint { margin: 0; font-size: 12px; color: var(--admin-muted); flex-basis: 100%; }
.ai-panel-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--admin-space-2); }
.ai-panel-head h2 { margin: 0; font-size: 17px; }
.ai-panel-head h3 { margin: 0; font-size: 15px; }
.ai-row-ops { display: inline-flex; flex-wrap: wrap; gap: var(--admin-space-2); align-items: center; }
.ai-model-cards {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: var(--admin-space-3); margin-top: var(--admin-space-3);
}
.ai-model-card {
  border: 1px solid var(--admin-border); border-radius: 12px; background: var(--admin-surface-solid);
  padding: var(--admin-space-3); display: grid; gap: var(--admin-space-2); align-content: start;
}
.ai-model-card__meta { margin: 0; font-size: 13px; }
.muted { color: var(--admin-muted); font-size: 13px; }
input[type=search] {
  border: 1px solid var(--admin-border); border-radius: 8px; padding: 6px 9px; background: var(--admin-surface-solid); color: inherit;
}
</style>
