<script setup>
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { useAbortable } from '../../../api/useAbortable'
import { canAdmin } from '../../../utils/adminAccess'
import { requestAdminStepUp } from '../../../utils/adminStepUp'

const props = defineProps({ mode: { type: String, required: true } })
const base = '/admin/ai/runtime'
const requests = useAbortable({ abortOnDeactivate: true })
const state = shallowRef(null)
const credentials = shallowRef([])
const versions = shallowRef([])
const instances = shallowRef([])
const form = ref(null)
const secret = ref('')
const filter = ref('')
const busy = ref(false)
const message = ref('')
const error = ref('')
const discovered = ref([])
const routing = ref([])
let mounted = true
let refreshTimer

const emptyProvider = () => ({ id: '', name: '', url: '', boundary: 'internal', adapter: 'openai', enabled: true })
const emptyModel = () => ({
  id: '', name: '', provider_id: '', upstream_id: '', kind: 'generation',
  enabled: false, capabilities: ['text', 'json'], credential_ids: [], parameters: {},
})
const clone = value => JSON.parse(JSON.stringify(value))
const shownModels = computed(() => {
  const query = filter.value.trim().toLowerCase()
  return (state.value?.draft?.models || []).filter(model =>
    [model.name, model.upstream_id, model.provider_id].some(item => item.toLowerCase().includes(query)))
})
const online = computed(() => instances.value.filter(instance => instance.online))
const applied = computed(() => online.value.filter(instance =>
  !instance.last_error && instance.applied_version === state.value?.activeVersion))
const versionBody = () => ({
  revision: state.value.revision,
  expectedActiveVersion: state.value.activeVersion,
})
const modelName = id => state.value.draft.models.find(item => item.id === id)?.name || id
const credentialName = row => `密钥 · ${row.id.slice(-8)}`
const categoryMessage = {
  address_not_approved: '服务地址尚未获得部署授权',
  credential_invalid: '访问密钥验证失败',
  credential_unavailable: '请选择有效的访问密钥',
  invalid_json: '模型未通过结构化输出测试',
  invalid_parameters: '模型不支持当前参数设置',
  timeout: '服务响应超时',
  circuit_open: '检测间隔未结束，请稍后再试',
  model_test_required: '请先检测所有已启用模型',
  network_error: '暂时无法连接模型服务',
}

async function load() {
  const data = await requests.createChannel('config').run(base + '/config', { skipErrorToast: true })
  if (!data) return
  state.value = data
  routing.value = clone(data.draft?.routes || [])
  if (!data.enabled) return
  const loads = []
  if (props.mode === 'models' && canAdmin('ai.credential.manage')) {
    loads.push(requests.createChannel('credentials').run(base + '/credentials').then(rows => {
      if (rows) credentials.value = rows
    }))
  }
  if (props.mode === 'policy') {
    loads.push(requests.createChannel('versions').run(base + '/versions').then(rows => {
      if (rows) versions.value = rows
    }))
    if (canAdmin('ai.health.read')) loads.push(loadInstances())
  }
  await Promise.all(loads)
}

async function loadInstances() {
  const rows = await requests.createChannel('instances').run(base + '/instances', { skipErrorToast: true })
  if (rows) instances.value = rows
}

async function action(fn) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    await fn()
  } catch (err) {
    if (mounted && !err?.cancelled) {
      error.value = categoryMessage[err?.details?.category] || err.message || '操作未完成'
    }
  } finally {
    if (mounted) busy.value = false
  }
}

function edit(kind, item) {
  secret.value = ''
  discovered.value = []
  form.value = {
    kind, existing: Boolean(item),
    value: item ? clone(item) : kind === 'providers' ? emptyProvider() : emptyModel(),
  }
}

function closeForm() {
  form.value = null
  secret.value = ''
  discovered.value = []
}

async function writeDraft(configuration) {
  return requests.createChannel('write').run(base + '/draft', {
    method: 'PUT', body: { revision: state.value.revision, configuration }, skipErrorToast: true,
  })
}

function saveResource() {
  return action(async () => {
    const { kind, existing, value } = form.value
    const configuration = clone(state.value.draft)
    const items = configuration[kind]
    if (!existing && items.some(item => item.id === value.id)) throw new Error('此标识已存在')
    if (kind === 'models') {
      value.parameters = Object.fromEntries(
        Object.entries(value.parameters).filter(([, setting]) => setting !== '' && setting !== null),
      )
    }
    configuration[kind] = [...items.filter(item => item.id !== value.id), clone(value)]
    if (await writeDraft(configuration)) {
      closeForm()
      await load()
      message.value = '已保存草稿'
    }
  })
}

function probe(model) {
  return action(async () => {
    const result = await requests.createChannel('write').run(base + '/models/test', {
      method: 'POST', body: { revision: state.value.revision, modelId: model.id }, skipErrorToast: true,
    })
    if (!result) return
    await load()
    if (!result.ok) throw new Error(categoryMessage[result.category] || '模型检测未通过，请检查服务设置')
    message.value = '模型检测通过'
  })
}

function discover() {
  return action(async () => {
    const model = form.value.value
    const rows = await requests.createChannel('write').run(
      `${base}/providers/${model.provider_id}/discover-models`, {
        method: 'POST',
        body: { revision: state.value.revision, credentialId: model.credential_ids[0] },
        skipErrorToast: true,
      },
    )
    if (rows) discovered.value = rows
    if (rows?.length === 0) message.value = '服务未返回可选模型，可手动填写'
  })
}

async function confirmed(path, purpose, target, body, description, preview = body) {
  const { stepUpGrant } = await requestAdminStepUp({
    purpose, targetResource: target, description, requestPayload: preview,
  })
  if (!mounted) return null
  return requests.createChannel('write').run(base + path, {
    method: 'POST', headers: { 'X-Step-Up-Grant': stepUpGrant }, body, skipErrorToast: true,
  })
}

function addCredential(provider, previousId = null) {
  closeForm()
  form.value = { kind: 'credential', provider, previousId, id: crypto.randomUUID() }
}

function saveCredential() {
  return action(async () => {
    const { id, provider, previousId } = form.value
    const key = secret.value.trim()
    secret.value = ''
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(key))
    const secretHash = Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('')
    const metadata = { id, providerId: provider, previousId, revision: state.value.revision }
    const result = await confirmed('/credentials', 'admin_ai_runtime_credential', id,
      { ...metadata, secret: key }, '确认保存新的访问密钥？', { ...metadata, secretHash })
    if (result) {
      closeForm()
      await load()
      message.value = '密钥已保存。可在模型设置中选择该密钥，检测通过后发布。'
    }
  })
}

function revoke(row) {
  return action(async () => {
    const result = await confirmed(`/credentials/${row.id}/revoke`, 'admin_ai_runtime_credential', row.id,
      { revision: state.value.revision }, '撤销后，正在排队的请求也将停止使用此密钥。')
    if (result) {
      await load()
      message.value = '访问密钥已撤销'
    }
  })
}

function eligible(scene) {
  const providers = state.value.draft.providers
  return state.value.draft.models.filter(model => {
    const provider = providers.find(item => item.id === model.provider_id)
    return model.enabled && provider?.enabled &&
      (!scene.internalOnly || provider.boundary === 'internal') &&
      scene.capabilities.every(capability => model.capabilities.includes(capability))
  })
}

function setTarget(scene, id) {
  const current = routing.value.find(item => item.scene === scene)
  if (current) {
    if (current.targets.length < 4 && !current.targets.includes(id)) current.targets.push(id)
  } else {
    routing.value.push({ scene, targets: [id], automatic_failover: true })
  }
}

function routeFor(scene) {
  return routing.value.find(item => item.scene === scene)
}

function move(scene, index, offset) {
  const targets = routeFor(scene).targets
  const [id] = targets.splice(index, 1)
  targets.splice(index + offset, 0, id)
}

function remove(scene, index) {
  const route = routeFor(scene)
  route.targets.splice(index, 1)
  if (!route.targets.length) routing.value = routing.value.filter(item => item.scene !== scene)
}

function saveRouting() {
  return action(async () => {
    const configuration = { ...state.value.draft, routes: clone(routing.value) }
    if (await writeDraft(configuration)) {
      await load()
      message.value = '业务分配草稿已保存'
    }
  })
}

function publish(version = null) {
  return action(async () => {
    const body = versionBody()
    if (!version) {
      const validated = await requests.createChannel('write').run(base + '/draft/validate', {
        method: 'POST', body: { revision: body.revision }, skipErrorToast: true,
      })
      if (!validated) return
    }
    const result = await confirmed(
      version ? `/versions/${version.id}/rollback` : '/draft/publish',
      version ? 'admin_ai_runtime_rollback' : 'admin_ai_runtime_publish',
      version ? version.id : 'draft', body,
      version ? `确认将历史版本 ${version.id} 发布为新版本？` : '确认将已保存的草稿发布到线上？',
    )
    if (!result) return
    await load()
    message.value = `已发布版本 ${result.version}`
    if (canAdmin('ai.health.read')) watchInstances(result.version)
  })
}

function watchInstances(version) {
  clearTimeout(refreshTimer)
  let checks = 0
  async function tick() {
    if (!mounted || document.hidden) return
    try {
      await loadInstances()
      if (online.value.length && online.value.every(row => row.applied_version === version && !row.last_error)) return
    } catch {
      error.value = '暂时无法读取实例状态'
    }
    if (mounted && ++checks < 8) refreshTimer = setTimeout(tick, 1000)
  }
  refreshTimer = setTimeout(tick, 1000)
}

onMounted(() => action(load))
onBeforeUnmount(() => {
  mounted = false
  clearTimeout(refreshTimer)
  secret.value = ''
})
</script>

<template>
  <div class="governance">
    <div v-if="error" class="panel error" role="alert">{{ error }} <button class="default-btn" @click="action(load)">刷新</button></div>
    <p v-if="message" class="panel" role="status">{{ message }}</p>
    <p v-if="!state && busy" role="status">正在读取配置…</p>
    <p v-else-if="state && !state.enabled" class="panel">当前环境尚未启用模型治理。</p>

    <template v-else-if="state?.enabled && mode === 'models'">
      <section class="panel">
        <div class="toolbar">
          <h2>模型管理</h2>
          <div class="controls">
            <input v-model="filter" type="search" aria-label="搜索模型" placeholder="搜索模型">
            <button v-if="canAdmin('ai.model.manage')" class="primary-btn" :disabled="busy" @click="edit('models')">添加模型</button>
          </div>
        </div>
        <p v-if="!shownModels.length" class="muted">没有匹配的模型。添加模型前，请先保存服务连接并登记访问密钥。</p>
        <div v-else class="cards">
          <article v-for="model in shownModels" :key="model.id" class="model">
            <div class="toolbar"><h3>{{ model.name }}</h3><span :class="model.enabled ? 'badge ready' : 'badge'">{{ model.enabled ? '草稿已启用' : '草稿已停用' }}</span></div>
            <p>{{ state.draft.providers.find(provider => provider.id === model.provider_id)?.name }} · {{ model.upstream_id }}</p>
            <p class="muted">{{ state.verified[model.id] ? '连接检测通过' : '待检测' }} · {{ model.credential_ids.length ? '已选择访问密钥' : '待选择访问密钥' }}</p>
            <div class="controls">
              <button v-if="canAdmin('ai.model.manage')" class="default-btn" :disabled="busy" @click="edit('models', model)">编辑设置</button>
              <button v-if="canAdmin('ai.model.test') && model.kind === 'generation'" class="default-btn" :disabled="busy" @click="probe(model)">检测模型</button>
            </div>
          </article>
        </div>
      </section>
      <section class="panel">
        <div class="toolbar"><h2>服务连接</h2><button v-if="canAdmin('ai.model.manage')" class="default-btn" :disabled="busy" @click="edit('providers')">添加服务</button></div>
        <p v-if="!state.draft.providers.length" class="muted">尚未添加服务。</p>
        <div v-for="provider in state.draft.providers" :key="provider.id" class="service">
          <div class="toolbar">
            <div><strong>{{ provider.name }}</strong><p class="muted">{{ provider.boundary === 'internal' ? '企业内部服务' : '已批准外部服务' }}</p></div>
            <div class="controls">
              <button v-if="canAdmin('ai.model.manage')" class="default-btn" :disabled="busy" @click="edit('providers', provider)">设置服务</button>
              <button v-if="canAdmin('ai.credential.manage')" class="default-btn" :disabled="busy" @click="addCredential(provider.id)">添加密钥</button>
            </div>
          </div>
          <ul v-if="canAdmin('ai.credential.manage')">
            <li v-for="row in credentials.filter(item => item.provider_id === provider.id)" :key="row.id">
              {{ credentialName(row) }} · {{ row.revoked_at ? '已撤销' : row.invalidated_at ? '异常' : '已登记' }}
              <button class="link-btn" :disabled="busy" @click="addCredential(provider.id, row.id)">更换</button>
              <button v-if="!row.revoked_at" class="link-btn" :disabled="busy" @click="revoke(row)">撤销</button>
            </li>
          </ul>
        </div>
      </section>
      <section v-if="form" class="panel" aria-label="模型服务设置">
        <div class="toolbar">
          <h2>{{ form.kind === 'providers' ? '连接服务' : form.kind === 'credential' ? '访问密钥' : '模型设置' }}</h2>
          <button class="default-btn" :disabled="busy" @click="closeForm">关闭</button>
        </div>
        <form v-if="form.kind === 'providers'" class="form" @submit.prevent="saveResource">
          <label>服务名称<input v-model.trim="form.value.name" required maxlength="100"></label>
          <label>连接地址<input v-model.trim="form.value.url" type="url" required placeholder="https://service.example/v1"></label>
          <label>服务标识<input v-model.trim="form.value.id" :disabled="form.existing" required pattern="[a-z0-9][a-z0-9_\-]{0,63}"></label>
          <label>数据处理范围<select v-model="form.value.boundary"><option value="internal">企业内部服务</option><option value="approved_external">已批准外部服务</option></select></label>
          <details><summary>高级设置</summary>
            <label>接入方式<select v-model="form.value.adapter"><option value="openai">OpenAI 兼容</option><option value="hermes">Hermes</option><option value="qwen_compatible">Qwen 兼容</option></select></label>
            <label class="check"><input v-model="form.value.enabled" type="checkbox">启用服务</label>
          </details>
          <button class="primary-btn" :disabled="busy">保存服务草稿</button>
        </form>
        <form v-else-if="form.kind === 'credential'" class="form" @submit.prevent="saveCredential">
          <label>服务提供方的访问密钥<input v-model="secret" type="password" autocomplete="new-password" required maxlength="2048"></label>
          <button class="primary-btn" :disabled="busy">验证身份并保存</button>
        </form>
        <form v-else class="form" @submit.prevent="saveResource">
          <label>显示名称<input v-model.trim="form.value.name" required maxlength="100"></label>
          <label>内部标识<input v-model.trim="form.value.id" :disabled="form.existing" required pattern="[a-z0-9][a-z0-9_\-]{0,63}"></label>
          <label>连接服务
            <select aria-label="连接服务" v-model="form.value.provider_id" required @change="form.value.credential_ids = []; discovered = []">
              <option disabled value="">选择服务</option>
              <option v-for="provider in state.draft.providers" :key="provider.id" :value="provider.id">{{ provider.name }}</option>
            </select>
          </label>
          <label>模型名称<input v-model.trim="form.value.upstream_id" list="discovered-models" required maxlength="200"></label>
          <datalist id="discovered-models"><option v-for="id in discovered" :key="id" :value="id" /></datalist>
          <label v-if="canAdmin('ai.credential.manage')">主访问密钥
            <select aria-label="主访问密钥" :value="form.value.credential_ids[0] || ''" @change="form.value.credential_ids = $event.target.value ? [$event.target.value] : []">
              <option value="">选择访问密钥</option>
              <option v-for="row in credentials.filter(item => item.provider_id === form.value.provider_id && !item.revoked_at && !item.invalidated_at)" :key="row.id" :value="row.id">{{ credentialName(row) }}</option>
            </select>
          </label>
          <button v-if="canAdmin('ai.model.test') && form.value.credential_ids.length" type="button" class="default-btn" :disabled="busy" @click="discover">获取服务模型列表</button>
          <label class="check"><input v-model="form.value.capabilities" type="checkbox" value="stream">用于流式报告</label>
          <label class="check"><input v-model="form.value.enabled" type="checkbox">在草稿中启用模型</label>
          <label>回答风格
            <select aria-label="回答风格" v-model.number="form.value.parameters.temperature">
              <option :value="null">跟随业务默认</option><option :value="0">精准严谨</option><option :value="0.4">均衡表现</option><option :value="0.8">灵活表达</option>
            </select>
          </label>
          <details><summary>高级参数</summary>
            <label>Temperature<input v-model.number="form.value.parameters.temperature" type="number" min="0" max="2" step="0.01"></label>
            <label>Top P<input v-model.number="form.value.parameters.top_p" type="number" min="0.01" max="1" step="0.01"></label>
            <label>最大输出长度<input v-model.number="form.value.parameters.max_output_tokens" type="number" min="1" max="8192"></label>
            <label>等待上限（秒）<input v-model.number="form.value.parameters.timeout_seconds" type="number" min="0.25" max="180" step="0.25"></label>
            <label>并发数量<input v-model.number="form.value.parameters.max_concurrency" type="number" min="1" max="64"></label>
          </details>
          <button class="primary-btn" :disabled="busy">保存模型草稿</button>
        </form>
      </section>
      <p class="muted">当前语义检索 {{ state.embedding.model }} · {{ state.embedding.dimensions }} 维</p>
    </template>

    <template v-else-if="state?.enabled && mode === 'policy'">
      <section class="panel">
        <div class="toolbar"><h2>业务模型分配</h2><button v-if="canAdmin('ai.routing.manage') && canAdmin('ai.model.manage')" class="primary-btn" :disabled="busy" @click="saveRouting">保存分配草稿</button></div>
        <div class="cards">
          <article v-for="scene in state.scenes" :key="scene.code" class="model">
            <h3>{{ scene.label }}</h3>
            <p v-if="scene.internalOnly" class="muted">仅使用企业内部服务</p>
            <p v-if="!routeFor(scene.code)">尚未分配模型</p>
            <ol v-else class="targets">
              <li v-for="(id, index) in routeFor(scene.code).targets" :key="id">
                {{ index === 0 ? '首选' : `备用 ${index}` }} · {{ modelName(id) }}
                <span v-if="canAdmin('ai.routing.manage')" class="controls">
                  <button class="link-btn" :disabled="index === 0" @click="move(scene.code, index, -1)">上移</button>
                  <button class="link-btn" :disabled="index + 1 === routeFor(scene.code).targets.length" @click="move(scene.code, index, 1)">下移</button>
                  <button class="link-btn" @click="remove(scene.code, index)">移除</button>
                </span>
              </li>
            </ol>
            <label v-if="routeFor(scene.code)" class="check">
              <input v-model="routeFor(scene.code).automatic_failover" type="checkbox" :disabled="!canAdmin('ai.routing.manage')">故障时自动切换
            </label>
            <select v-if="canAdmin('ai.routing.manage')" aria-label="添加候选模型" value=""
              :disabled="(routeFor(scene.code)?.targets.length || 0) >= 4"
              @change="setTarget(scene.code, $event.target.value); $event.target.value = ''">
              <option disabled value="">添加候选模型</option>
              <option v-for="model in eligible(scene).filter(item => !routeFor(scene.code)?.targets.includes(item.id))" :key="model.id" :value="model.id">{{ model.name }}</option>
            </select>
          </article>
        </div>
      </section>
      <section class="panel">
        <div class="toolbar">
          <h2>配置发布</h2>
          <button v-if="canAdmin('ai.runtime.publish')" class="primary-btn" :disabled="busy" @click="publish()">验证并发布</button>
        </div>
        <p>线上版本 {{ state.activeVersion ?? '尚未发布' }} · 草稿修订 {{ state.revision }}</p>
        <template v-if="canAdmin('ai.health.read')">
          <p v-if="!online.length">暂无在线实例上报</p>
          <p v-else>{{ applied.length }} / {{ online.length }} 个在线实例已生效<span v-if="online.some(row => row.last_error)"> · 部分实例加载异常</span></p>
          <details v-if="instances.length"><summary>运行实例详情</summary>
            <ul><li v-for="row in instances" :key="row.id">{{ row.role }} · PID {{ row.pid }} · {{ row.online ? (row.last_error ? '加载异常' : `版本 ${row.applied_version ?? '等待同步'}`) : '离线' }}</li></ul>
          </details>
        </template>
        <details v-if="versions.length"><summary>发布历史</summary>
          <ul><li v-for="version in versions" :key="version.id">
            版本 {{ version.id }} · {{ new Date(version.published_at).toLocaleString() }}
            <button v-if="canAdmin('ai.runtime.rollback') && version.id !== state.activeVersion" class="link-btn" :disabled="busy" @click="publish(version)">回滚至此版本</button>
          </li></ul>
        </details>
      </section>
    </template>
  </div>
</template>

<style scoped>
.governance { display: grid; gap: 14px; }
.panel, .model { background: var(--admin-surface); border: 1px solid var(--admin-border); border-radius: 12px; padding: 16px; }
.toolbar, .controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.toolbar { justify-content: space-between; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(265px, 100%), 1fr)); gap: 12px; margin-top: 12px; }
h2, h3 { margin: 0; }
h2 { font-size: 17px; }
h3 { font-size: 15px; }
p, li { font-size: 13px; }
p, ul, ol { margin: 8px 0; }
.muted { color: var(--admin-muted); }
.badge { border-radius: 16px; padding: 4px 8px; background: var(--admin-border); font-size: 12px; }
.ready { color: #166443; background: #e8f5ee; }
.error { color: #992b2b; }
.service { border-top: 1px solid var(--admin-border); margin-top: 12px; padding-top: 12px; }
.form { display: grid; align-items: end; grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr)); gap: 14px; margin-top: 12px; }
.form label { display: grid; gap: 5px; font-size: 13px; }
input:not([type=checkbox]), select { border: 1px solid var(--admin-border); border-radius: 7px; padding: 6px 9px; max-width: 100%; background: var(--admin-surface); color: inherit; }
label.check { display: flex; gap: 6px; align-items: center; margin: 6px 0; }
details { padding: 6px 0; }
summary { cursor: pointer; }
.targets li { margin: 6px 0; }
.link-btn { color: var(--admin-primary); border: 0; background: transparent; cursor: pointer; padding: 4px; }
button:disabled { opacity: .5; cursor: default; }
</style>
