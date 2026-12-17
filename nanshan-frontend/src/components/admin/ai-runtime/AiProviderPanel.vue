<script setup>
/**
 * 服务连接与访问密钥管理（多密钥并存，支持更换与撤销）。
 * 密钥展示只出现尾号与状态；明文仅在新增/更换表单中出现一次。
 */
import { computed, reactive, ref } from 'vue'
import AiStatusChip from './AiStatusChip.vue'

const props = defineProps({
  providers: { type: Array, default: () => [] },
  credentials: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  canManage: { type: Boolean, default: true },
  canCredential: { type: Boolean, default: true },
})

const emit = defineEmits(['save-provider', 'add-credential', 'revoke-credential', 'edit-provider'])

const editing = ref(null) // { existing, value }
const credForm = ref(null) // { providerId, previousId, secret }
const draft = reactive({ id: '', name: '', url: '', boundary: 'internal', adapter: 'openai', enabled: true })

function startProvider(provider = null) {
  Object.assign(draft, provider ? JSON.parse(JSON.stringify(provider)) : {
    id: '', name: '', url: '', boundary: 'internal', adapter: 'openai', enabled: true,
  })
  editing.value = { existing: Boolean(provider) }
  credForm.value = null
  emit('edit-provider', Boolean(provider))
}

function startCredential(providerId, previousId = null) {
  credForm.value = { providerId, previousId, secret: '' }
  editing.value = null
}

function submitProvider() {
  emit('save-provider', JSON.parse(JSON.stringify(draft)), editing.value?.existing)
  editing.value = null
}

function submitCredential() {
  const { providerId, previousId, secret } = credForm.value
  emit('add-credential', { providerId, previousId, secret })
  credForm.value = null
}

function close() {
  editing.value = null
  credForm.value = null
}

function credentialsOf(providerId) {
  return props.credentials.filter((row) => row.provider_id === providerId)
}

function statusOf(row) {
  if (row.revoked_at) return { label: '已撤销', tone: 'neutral' }
  if (row.invalidated_at) return { label: '已失效', tone: 'danger' }
  return { label: '可用', tone: 'success' }
}

const formTitle = computed(() => {
  if (credForm.value) return credForm.value.previousId ? '更换访问密钥' : '添加访问密钥'
  return editing.value?.existing ? '设置服务' : '连接服务'
})
</script>

<template>
  <section class="panel ai-provider-panel">
    <div class="ai-panel-head">
      <h2>服务连接</h2>
      <button v-if="canManage" class="default-btn" :disabled="busy" @click="startProvider()">添加服务</button>
    </div>
    <p v-if="!providers.length" class="muted">尚未添加服务。添加模型前，请先保存服务连接并登记访问密钥。</p>
    <div v-for="provider in providers" :key="provider.id" class="ai-provider">
      <div class="ai-panel-head">
        <div>
          <strong>{{ provider.name }}</strong>
          <p class="muted">{{ provider.boundary === 'internal' ? '企业内部服务' : '已批准外部服务' }} · {{ provider.url }}</p>
        </div>
        <div class="ai-row-ops">
          <button v-if="canManage" class="default-btn" :disabled="busy" @click="startProvider(provider)">设置服务</button>
          <button v-if="canCredential" class="default-btn" :disabled="busy" @click="startCredential(provider.id)">添加密钥</button>
        </div>
      </div>
      <ul v-if="canCredential" class="ai-cred-rows">
        <li v-for="row in credentialsOf(provider.id)" :key="row.id">
          <span>密钥 · {{ row.id.slice(-8) }}</span>
          <AiStatusChip :label="statusOf(row).label" :tone="statusOf(row).tone" />
          <span class="ai-row-ops">
            <button class="link-btn" :disabled="busy" @click="startCredential(provider.id, row.id)">更换</button>
            <button v-if="!row.revoked_at" class="link-btn" :disabled="busy" @click="emit('revoke-credential', row)">撤销</button>
          </span>
        </li>
      </ul>
    </div>

    <form v-if="editing" class="ai-form" @submit.prevent="submitProvider">
      <h3>{{ formTitle }}</h3>
      <label class="ai-field">服务名称<input v-model.trim="draft.name" required maxlength="100"></label>
      <label class="ai-field">连接地址<input v-model.trim="draft.url" type="url" required placeholder="https://service.example/v1"></label>
      <label class="ai-field">服务标识<input v-model.trim="draft.id" :disabled="editing.existing" required pattern="[a-z0-9][a-z0-9_\-]{0,63}"></label>
      <label class="ai-field">数据处理范围
        <select v-model="draft.boundary">
          <option value="internal">企业内部服务</option>
          <option value="approved_external">已批准外部服务</option>
        </select>
      </label>
      <label class="ai-field">接入方式
        <select v-model="draft.adapter">
          <option value="openai">OpenAI 兼容</option>
          <option value="hermes">Hermes</option>
          <option value="qwen_compatible">Qwen 兼容</option>
        </select>
      </label>
      <label class="ai-check"><input v-model="draft.enabled" type="checkbox">启用服务</label>
      <div class="ai-row-ops">
        <button class="primary-btn" :disabled="busy">保存服务草稿</button>
        <button type="button" class="default-btn" :disabled="busy" @click="close">取消</button>
      </div>
    </form>

    <form v-if="credForm" class="ai-form" @submit.prevent="submitCredential">
      <h3>{{ formTitle }}</h3>
      <p class="muted">密钥仅在保存时提交一次，界面与日志只保留尾号与摘要。</p>
      <label class="ai-field">服务提供方的访问密钥
        <input v-model="credForm.secret" type="password" autocomplete="new-password" required maxlength="2048">
      </label>
      <div class="ai-row-ops">
        <button class="primary-btn" :disabled="busy">验证身份并保存</button>
        <button type="button" class="default-btn" :disabled="busy" @click="close">取消</button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.ai-provider-panel { display: grid; gap: var(--admin-space-3); }
.ai-panel-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--admin-space-2); }
.ai-panel-head h2 { margin: 0; font-size: 17px; }
.ai-provider { border-top: 1px solid var(--admin-border); padding-top: var(--admin-space-3); display: grid; gap: var(--admin-space-2); }
.ai-cred-rows { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--admin-space-1); }
.ai-cred-rows li {
  display: flex; flex-wrap: wrap; align-items: center; gap: var(--admin-space-2);
  font-size: 13px; border: 1px solid var(--admin-border); border-radius: 8px; padding: var(--admin-space-1) var(--admin-space-2);
}
.ai-row-ops { display: inline-flex; gap: var(--admin-space-2); align-items: center; margin-left: auto; }
.ai-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr)); gap: var(--admin-space-3); align-items: end; border-top: 1px solid var(--admin-border); padding-top: var(--admin-space-3); }
.ai-form h3 { grid-column: 1 / -1; margin: 0; font-size: 15px; }
.ai-form p { grid-column: 1 / -1; margin: 0; }
.ai-field { display: grid; gap: var(--admin-space-1); font-size: 13px; }
.ai-check { display: flex; gap: var(--admin-space-2); align-items: center; font-size: 13px; }
.muted { color: var(--admin-muted); font-size: 13px; margin: 0; }
.link-btn { color: var(--admin-primary-solid); border: 0; background: transparent; cursor: pointer; padding: 2px 4px; font-size: 12px; }
input:not([type=checkbox]), select {
  border: 1px solid var(--admin-border); border-radius: 8px; padding: 6px 9px; background: var(--admin-surface-solid); color: inherit;
}
</style>
