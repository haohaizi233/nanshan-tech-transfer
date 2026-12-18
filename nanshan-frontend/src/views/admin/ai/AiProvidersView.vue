<script setup>
/**
 * 服务与密钥（Batch C）：服务表格 + 详情 Drawer + 密钥紧凑表格 + 安全确认。
 * 密钥只显示尾号；明文只在 AiCredentialDrawer 内短暂存在；撤销前展示真实依赖。
 */
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { cloneDeep } from '../../../composables/ai-runtime/cloneHelpers.js'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiCredentials } from '../../../composables/ai-runtime/useAiCredentials'
import { analyzeCredentialImpact } from '../../../utils/ai-runtime/credentialImpact.js'
import AiCredentialDrawer from '../../../components/admin/ai-runtime/AiCredentialDrawer.vue'

const { config, actions } = useAiManagementContext()
const credentials = useAiCredentials({ config, actions })
const canCredential = computed(() => canAdmin('ai.credential.manage'))
const canManage = computed(() => canAdmin('ai.model.manage'))

const providers = computed(() => config.draft.value.providers || [])
const models = computed(() => config.draft.value.models || [])
const activeModels = computed(() => config.activeConfiguration.value?.models || [])
const credsOf = (id) => credentials.credentials.value.filter((c) => c.provider_id === id)
const modelsOf = (id) => models.value.filter((m) => m.provider_id === id).length
const credStatus = (row) => row.revoked_at ? '已撤销' : row.invalidated_at ? '已失效' : '可用'
const credStatusTone = (row) => row.revoked_at ? 'neutral' : row.invalidated_at ? 'danger' : 'success'
const usableCount = (id) => credsOf(id).filter((c) => !c.revoked_at && !c.invalidated_at).length

const detailOpen = ref(false)
const detailProvider = ref(null)
const credOpen = ref(false)
const credTarget = ref(null)
const revokeTarget = ref(null)

function openDetail(provider) {
  detailProvider.value = cloneDeep(provider)
  detailOpen.value = true
}
function closeDetail() { detailOpen.value = false; detailProvider.value = null }
function openCredential(providerId, previousId = null) {
  credTarget.value = { providerId, previousId }
  credOpen.value = true
}
function closeCredential() { credOpen.value = false; credTarget.value = null }
function saveCredential(secret) {
  const target = credTarget.value
  return actions.runKey(`credential:save:${target.providerId}`, async () => {
    if (await credentials.createCredential({ ...target, secret })) {
      await credentials.load()
      closeCredential()
      actions.notify('密钥已保存。可在模型设置中选择该密钥，检测通过后发布。')
    }
  })
}
function impactOf(row) {
  return analyzeCredentialImpact(row, { draftModels: models.value, activeModels: activeModels.value })
}
function confirmRevoke(row) {
  revokeTarget.value = row
}
function doRevoke() {
  const row = revokeTarget.value
  revokeTarget.value = null
  return actions.run(async () => {
    if (await credentials.revokeCredential(row)) {
      await credentials.load()
      actions.notify('访问密钥已撤销')
    }
  })
}
function saveProvider(value, existing) {
  return actions.run(async () => {
    const configuration = cloneDeep(config.draft.value)
    if (!existing && configuration.providers.some((item) => item.id === value.id)) throw new Error('此服务标识已存在')
    configuration.providers = [...configuration.providers.filter((item) => item.id !== value.id), value]
    if (await config.writeDraft(configuration)) {
      await config.refresh()
      closeDetail()
      actions.notify('已保存服务草稿')
    }
  })
}

onMounted(() => credentials.load())
onBeforeUnmount(() => credentials.dispose())
</script>

<template>
  <section v-if="!canCredential" class="ai-feedback ai-feedback--restricted" role="status">当前账号无权查看服务连接与访问密钥。</section>
  <template v-else>
    <section class="ai-card">
      <div class="ai-card__head">
        <div><h2 class="ai-card__title">服务连接</h2><p class="ai-card__hint">连接地址仅展示摘要，完整地址在详情中查看。</p></div>
      </div>
      <div class="ai-table-wrap">
        <table class="ai-table">
          <thead><tr><th>服务名称</th><th>连接地址</th><th>关联模型</th><th>可用密钥</th><th>状态</th><th style="text-align:right">操作</th></tr></thead>
          <tbody>
            <tr v-for="provider in providers" :key="provider.id">
              <td><span class="ai-table__name">{{ provider.name }}</span><span class="ai-table__sub">{{ provider.boundary === 'internal' ? '企业内部服务' : '已批准外部服务' }} · {{ provider.adapter }}</span></td>
              <td><span class="ai-table__truncate" :title="provider.url">{{ provider.url }}</span></td>
              <td class="ai-table__num">{{ modelsOf(provider.id) }}</td>
              <td class="ai-table__num">{{ usableCount(provider.id) }}</td>
              <td><span class="ai-status" :class="provider.enabled ? 'ai-status--success' : 'ai-status--neutral'"><span class="ai-status__dot" />{{ provider.enabled ? '已启用' : '已停用' }}</span></td>
              <td><div class="ai-table__ops"><button class="aim-btn aim-btn--ghost aim-btn--sm" @click="openDetail(provider)">详情</button></div></td>
            </tr>
            <tr v-if="!providers.length"><td colspan="6"><div class="ai-empty"><span class="ai-empty__title">尚未添加服务连接</span>添加服务并登记访问密钥后，才能配置模型。</div></td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="ai-card">
      <div class="ai-card__head">
        <div><h2 class="ai-card__title">访问密钥</h2><p class="ai-card__hint">仅显示安全尾号，不显示完整密钥。</p></div>
        <select v-if="providers.length" aria-label="选择服务添加密钥" :value="''" @change="openCredential($event.target.value, null); $event.target.value = ''">
          <option disabled value="">添加密钥到服务…</option>
          <option v-for="provider in providers" :key="provider.id" :value="provider.id">{{ provider.name }}</option>
        </select>
      </div>
      <div class="ai-table-wrap">
        <table class="ai-table">
          <thead><tr><th>安全标识</th><th>所属服务</th><th>状态</th><th>关联模型</th><th style="text-align:right">操作</th></tr></thead>
          <tbody>
            <tr v-for="row in credentials.credentials.value" :key="row.id">
              <td class="ai-table__num">密钥 · {{ row.id.slice(-8) }}</td>
              <td>{{ providers.find((p) => p.id === row.provider_id)?.name || row.provider_id }}</td>
              <td><span class="ai-status" :class="`ai-status--${credStatusTone(row)}`"><span class="ai-status__dot" />{{ credStatus(row) }}</span></td>
              <td>{{ impactOf(row).draftUsers.length }}</td>
              <td>
                <div class="ai-table__ops">
                  <button class="aim-btn aim-btn--ghost aim-btn--sm" :disabled="actions.busy.value" @click="openCredential(row.provider_id, row.id)">更换</button>
                  <button v-if="!row.revoked_at" class="aim-btn aim-btn--ghost aim-btn--sm" :disabled="actions.busy.value" @click="confirmRevoke(row)">撤销</button>
                </div>
              </td>
            </tr>
            <tr v-if="!credentials.credentials.value.length"><td colspan="5"><div class="ai-empty">暂无访问密钥。</div></td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 服务详情 Drawer -->
    <div v-if="detailOpen" class="ai-drawer-backdrop" @mousedown.self="closeDetail()">
      <section class="ai-drawer" role="dialog" aria-modal="true" aria-label="服务详情">
        <header class="ai-drawer__head"><h2>{{ detailProvider.name }}</h2><button class="aim-btn aim-btn--ghost aim-btn--sm" @click="closeDetail">关闭</button></header>
        <div class="ai-drawer__body">
          <p class="ai-card__hint">{{ detailProvider.boundary === 'internal' ? '企业内部服务' : '已批准外部服务' }} · {{ detailProvider.adapter }} · {{ detailProvider.enabled ? '已启用' : '已停用' }}</p>
          <label class="ai-field">连接地址<input :value="detailProvider.url" readonly></label>
          <label class="ai-field">服务标识<input :value="detailProvider.id" readonly></label>
          <h3 style="font-size:14px;margin:16px 0 8px">关联模型（{{ modelsOf(detailProvider.id) }}）</h3>
          <p v-for="m in models.filter((x) => x.provider_id === detailProvider.id)" :key="m.id" class="ai-card__hint">{{ m.name }} · {{ m.upstream_id }}</p>
          <p v-if="!modelsOf(detailProvider.id)" class="ai-card__hint">暂无关联模型。</p>
          <h3 style="font-size:14px;margin:16px 0 8px">访问密钥（{{ usableCount(detailProvider.id) }} 可用）</h3>
          <p v-for="c in credsOf(detailProvider.id)" :key="c.id" class="ai-card__hint">密钥 · {{ c.id.slice(-8) }} · {{ credStatus(c) }}</p>
          <p v-if="!credsOf(detailProvider.id).length" class="ai-card__hint">暂无密钥。</p>
        </div>
      </section>
    </div>

    <AiCredentialDrawer
      v-if="credOpen"
      :provider-name="providers.find((p) => p.id === credTarget.providerId)?.name || ''"
      :previous-id="credTarget.previousId"
      :busy="actions.busy.value"
      @save="saveCredential"
      @cancel="closeCredential"
    />

    <!-- 撤销风险确认：展示真实依赖与可逆性 -->
    <div v-if="revokeTarget" class="ai-drawer-backdrop" @mousedown.self="revokeTarget = null">
      <section class="ai-drawer" style="width:min(460px,100vw)" role="alertdialog" aria-modal="true" aria-label="撤销访问密钥">
        <header class="ai-drawer__head"><h2>撤销访问密钥</h2><button class="aim-btn aim-btn--ghost aim-btn--sm" @click="revokeTarget = null">关闭</button></header>
        <div class="ai-drawer__body">
          <p class="ai-table__name">密钥 · {{ revokeTarget.id.slice(-8) }}</p>
          <p class="ai-feedback" :class="impactOf(revokeTarget).inProduction ? 'ai-feedback--error' : 'ai-feedback--info'">{{ impactOf(revokeTarget).summary }}</p>
          <p v-if="impactOf(revokeTarget).activeUsers.length" class="ai-card__hint">线上模型：{{ impactOf(revokeTarget).activeUsers.join('、') }}</p>
          <p v-if="impactOf(revokeTarget).draftOnly.length" class="ai-card__hint">草稿模型：{{ impactOf(revokeTarget).draftOnly.join('、') }}</p>
          <p class="ai-card__hint">此操作不可直接逆转；需要重新登记密钥并发布。撤销与新增均需验证身份。</p>
        </div>
        <footer class="ai-drawer__foot">
          <span class="ai-card__hint">请确认影响范围后操作。</span>
          <span class="ai-drawer__foot-ops">
            <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="revokeTarget = null">取消</button>
            <button class="aim-btn aim-btn--danger aim-btn--sm" :disabled="actions.busy.value" @click="doRevoke">验证身份并撤销</button>
          </span>
        </footer>
      </section>
    </div>
  </template>
</template>
