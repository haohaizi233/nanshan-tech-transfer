<script setup>
/** 服务与密钥独立视图（Batch A 骨架，Batch C 深化 Drawer/风险确认）。 */
import { computed } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiCredentials } from '../../../composables/ai-runtime/useAiCredentials'

const { config, actions } = useAiManagementContext()
const credentials = useAiCredentials({ config, actions })
const canCredential = computed(() => canAdmin('ai.credential.manage'))
const providers = computed(() => config.draft.value.providers || [])
const models = computed(() => config.draft.value.models || [])
const credsOf = (id) => credentials.credentials.value.filter((c) => c.provider_id === id)
const modelsOf = (id) => models.value.filter((m) => m.provider_id === id).length
const credStatus = (row) => row.revoked_at ? '已撤销' : row.invalidated_at ? '已失效' : '可用'
</script>

<template>
  <section v-if="!canCredential" class="ai-feedback ai-feedback--restricted" role="status">当前账号无权查看服务连接与访问密钥。</section>
  <template v-else>
    <section class="ai-card">
      <div class="ai-card__head">
        <div><h2 class="ai-card__title">服务连接</h2><p class="ai-card__hint">连接地址仅展示脱敏摘要，完整配置在详情中查看。</p></div>
      </div>
      <div class="ai-table-wrap">
        <table class="ai-table">
          <thead><tr><th>服务名称</th><th>连接地址</th><th>关联模型</th><th>可用密钥</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="provider in providers" :key="provider.id">
              <td><span class="ai-table__name">{{ provider.name }}</span><span class="ai-table__sub">{{ provider.boundary === 'internal' ? '企业内部服务' : '已批准外部服务' }}</span></td>
              <td><span class="ai-table__truncate" :title="provider.url">{{ provider.url }}</span></td>
              <td class="ai-table__num">{{ modelsOf(provider.id) }}</td>
              <td class="ai-table__num">{{ credsOf(provider.id).filter((c) => !c.revoked_at && !c.invalidated_at).length }}</td>
              <td><span class="ai-status" :class="provider.enabled ? 'ai-status--success' : 'ai-status--neutral'"><span class="ai-status__dot" />{{ provider.enabled ? '已启用' : '已停用' }}</span></td>
            </tr>
            <tr v-if="!providers.length"><td colspan="5"><div class="ai-empty"><span class="ai-empty__title">尚未添加服务连接</span>添加服务并登记访问密钥后，才能配置模型。</div></td></tr>
          </tbody>
        </table>
      </div>
    </section>
    <section class="ai-card">
      <div class="ai-card__head"><h2 class="ai-card__title">访问密钥</h2></div>
      <div class="ai-table-wrap">
        <table class="ai-table">
          <thead><tr><th>安全标识</th><th>所属服务</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="row in credentials.credentials.value" :key="row.id">
              <td class="ai-table__num">密钥 · {{ row.id.slice(-8) }}</td>
              <td>{{ providers.find((p) => p.id === row.provider_id)?.name || row.provider_id }}</td>
              <td>{{ credStatus(row) }}</td>
            </tr>
            <tr v-if="!credentials.credentials.value.length"><td colspan="3"><div class="ai-empty">暂无访问密钥。</div></td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </template>
</template>
