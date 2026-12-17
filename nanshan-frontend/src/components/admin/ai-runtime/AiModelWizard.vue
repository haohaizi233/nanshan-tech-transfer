<script setup>
/**
 * 添加 / 编辑模型的一体化向导。
 *
 * 步骤：基础信息 → 服务与密钥 → 调用参数 → 检测确认。
 * - 新建时自动资源 ID（已存在资源的 ID 不允许改变）。
 * - 多密钥按顺序排列（credential_ids 顺序即主备顺序），更换主密钥不清空备用密钥。
 * - 参数预设（回答风格 / 详细程度 / 任务等待）映射后端真实参数，手动值显示「自定义」。
 * - 模型发现可选；失败时允许手动填写上游模型标识。
 */
import { computed, reactive, ref, watch } from 'vue'
import AiStatusChip from './AiStatusChip.vue'
import {
  CUSTOM,
  PARAM_LIMITS,
  PRESET_GROUPS,
  applyPreset,
  coerceParameterValue,
  describeSelection,
} from '../../../utils/ai-runtime/parameterPresets.js'
import { isValidResourceId } from '../../../utils/ai-runtime/resourceId.js'
import { cloneDeep } from '../../../composables/ai-runtime/cloneHelpers.js'

const props = defineProps({
  modelValue: { type: Object, default: null }, // 编辑目标（null = 新建）
  providers: { type: Array, default: () => [] },
  credentials: { type: Array, default: () => [] },
  createModelDraft: { type: Function, required: true },
  discoverModels: { type: Function, required: true },
  probeModel: { type: Function, required: true },
  busy: { type: Boolean, default: false },
})

const emit = defineEmits(['save', 'cancel', 'message'])

const step = ref(0)
const steps = ['基础信息', '服务与密钥', '调用参数', '检测确认']
const CAPABILITY_OPTIONS = [
  { value: 'text', label: '文本' },
  { value: 'json', label: '结构化输出' },
  { value: 'stream', label: '用于流式报告' },
  { value: 'reasoning', label: '推理' },
  { value: 'tools', label: '工具调用' },
  { value: 'vision', label: '视觉' },
  { value: 'embedding', label: '向量化' },
]
const discovered = ref([])
const discovering = ref(false)
const probing = ref(false)
const probeResult = ref(null)
const form = reactive({})

watch(
  () => props.modelValue,
  (value) => {
    const source = value ? cloneDeep(value) : props.createModelDraft('')
    Object.keys(form).forEach((key) => delete form[key])
    Object.assign(form, source)
    if (!form.parameters) form.parameters = {}
    if (!Array.isArray(form.credential_ids)) form.credential_ids = []
    if (!Array.isArray(form.capabilities)) form.capabilities = ['text']
    step.value = 0
    discovered.value = []
    probeResult.value = null
  },
  { immediate: true },
)

const isEditing = computed(() => Boolean(props.modelValue))
/** 全部可调参数（预设字段 + 高级字段），手动改动后预设显示为「自定义」 */
const PARAM_FIELDS = Object.keys(PARAM_LIMITS)
const usableCredentials = computed(() => props.credentials.filter(
  (row) => row.provider_id === form.provider_id && !row.revoked_at && !row.invalidated_at,
))

const selections = computed(() => ({
  answerStyle: describeSelection('answerStyle', form.parameters),
  detailLevel: describeSelection('detailLevel', form.parameters),
  waiting: describeSelection('waiting', form.parameters),
}))

function onPreset(groupKey, event) {
  const key = event.target.value
  if (key === CUSTOM) return
  form.parameters = applyPreset(groupKey, key, form.parameters)
}

function onParamInput(field, event) {
  const raw = event.target.value
  form.parameters = { ...form.parameters, [field]: coerceParameterValue(field, raw) }
}

function onIntegerInput(field, event) {
  const raw = event.target.value
  if (raw === '') {
    form[field] = null
    return
  }
  const numeric = Number(raw)
  form[field] = Number.isFinite(numeric) ? Math.round(numeric) : null
}

function toggleCapability(value, checked) {
  const next = new Set(form.capabilities || [])
  if (checked) next.add(value)
  else next.delete(value)
  form.capabilities = [...next]
}

// 后端约束：kind 与 embedding 能力必须一致
watch(() => form.kind, (kind) => {
  const next = new Set(form.capabilities || [])
  if (kind === 'embedding') next.add('embedding')
  else next.delete('embedding')
  form.capabilities = [...next]
})

function moveCredential(index, offset) {
  const next = index + offset
  if (next < 0 || next >= form.credential_ids.length) return
  const list = [...form.credential_ids]
  const [id] = list.splice(index, 1)
  list.splice(next, 0, id)
  form.credential_ids = list
}

function removeCredential(index) {
  form.credential_ids = form.credential_ids.filter((_, i) => i !== index)
}

function addCredential(event) {
  const id = event.target.value
  event.target.value = ''
  if (id && !form.credential_ids.includes(id)) form.credential_ids = [...form.credential_ids, id]
}

async function discover() {
  if (!form.provider_id || !form.credential_ids.length) return
  discovering.value = true
  try {
    discovered.value = await props.discoverModels(form.provider_id, form.credential_ids[0])
    if (!discovered.value.length) emit('message', '服务未返回可选模型，可手动填写')
  } finally {
    discovering.value = false
  }
}

async function probe() {
  probing.value = true
  probeResult.value = null
  try {
    probeResult.value = await props.probeModel({ id: form.id })
    if (probeResult.value?.ok) emit('message', '模型检测通过')
  } finally {
    probing.value = false
  }
}

const stepValid = computed(() => {
  if (step.value === 0) return Boolean(form.name && isValidResourceId(form.id))
  if (step.value === 1) return Boolean(form.provider_id && form.upstream_id)
  return true
})

const canSubmit = computed(() => Boolean(form.name && form.id && form.provider_id && form.upstream_id))

function submit() {
  if (!canSubmit.value || props.busy) return
  emit('save', cloneDeep(form))
}

function next() {
  if (step.value < steps.length - 1 && stepValid.value) step.value += 1
}

function back() {
  if (step.value > 0) step.value -= 1
}

defineExpose({ isEditing })
</script>

<template>
  <form class="ai-wizard" aria-label="模型设置向导" @submit.prevent="submit">
    <ol class="ai-wizard__steps" aria-label="向导步骤">
      <li
        v-for="(name, index) in steps"
        :key="name"
        :class="['ai-wizard__step', { 'is-active': index === step, 'is-done': index < step }]"
      >
        <button type="button" :disabled="index > step" @click="step = index">
          <span class="ai-wizard__step-no">{{ index + 1 }}</span>{{ name }}
        </button>
      </li>
    </ol>

    <section v-show="step === 0" class="ai-wizard__panel">
      <label class="ai-field">显示名称
        <input v-model.trim="form.name" required maxlength="100" placeholder="例如：智能对话主模型">
      </label>
      <label class="ai-field">内部标识
        <input v-model.trim="form.id" required pattern="[a-z0-9][a-z0-9_\-]{0,63}" :disabled="isEditing">
        <small v-if="!isEditing">保存后不可修改；留空自动生成。</small>
      </label>
      <label class="ai-field">模型类型
        <select v-model="form.kind">
          <option value="generation">生成模型</option>
          <option value="embedding">向量模型</option>
        </select>
      </label>
      <label class="ai-field">上下文窗口（Token）
        <input :value="form.context_window ?? ''" type="number" min="256" max="4194304"
          @input="onIntegerInput('context_window', $event)">
      </label>
      <label class="ai-field">最大输出长度（Token）
        <input :value="form.output_limit ?? ''" type="number" min="1" max="8192"
          @input="onIntegerInput('output_limit', $event)">
      </label>
      <label class="ai-check"><input v-model="form.enabled" type="checkbox">在草稿中启用模型</label>
      <div class="ai-field ai-field--full">
        <span class="ai-field__label">能力标签</span>
        <div class="ai-cap-rows">
          <label v-for="cap in CAPABILITY_OPTIONS" :key="cap.value" class="ai-check">
            <input type="checkbox" :checked="form.capabilities.includes(cap.value)"
              :disabled="cap.value === 'embedding'"
              @change="toggleCapability(cap.value, $event.target.checked)">{{ cap.label }}
          </label>
        </div>
        <small>能力决定哪些业务场景可以使用该模型；向量模型自动包含「向量化」。</small>
      </div>
    </section>

    <section v-show="step === 1" class="ai-wizard__panel">
      <label class="ai-field">连接服务
        <select v-model="form.provider_id" required @change="form.credential_ids = []; discovered = []">
          <option disabled value="">选择服务</option>
          <option v-for="provider in providers" :key="provider.id" :value="provider.id">{{ provider.name }}</option>
        </select>
      </label>
      <label class="ai-field">上游模型标识
        <input v-model.trim="form.upstream_id" list="ai-discovered-models" required maxlength="200"
          placeholder="例如：gpt-4o-mini">
        <datalist id="ai-discovered-models">
          <option v-for="id in discovered" :key="id" :value="id" />
        </datalist>
      </label>
      <div class="ai-field">
        <span class="ai-field__label">访问密钥（按顺序即主备顺序）</span>
        <ol class="ai-cred-list" aria-label="已选密钥">
          <li v-for="(id, index) in form.credential_ids" :key="id">
            <span class="ai-cred-list__name">密钥 · {{ id.slice(-8) }}<template v-if="index === 0"> · 主</template><template v-else> · 备 {{ index }}</template></span>
            <span class="ai-cred-list__ops">
              <button type="button" class="link-btn" :disabled="index === 0" @click="moveCredential(index, -1)">上移</button>
              <button type="button" class="link-btn" :disabled="index + 1 === form.credential_ids.length" @click="moveCredential(index, 1)">下移</button>
              <button type="button" class="link-btn" @click="removeCredential(index)">移除</button>
            </span>
          </li>
        </ol>
        <select aria-label="添加访问密钥" value="" :disabled="!form.provider_id" @change="addCredential">
          <option disabled value="">添加访问密钥</option>
          <option v-for="row in usableCredentials.filter(item => !form.credential_ids.includes(item.id))" :key="row.id" :value="row.id">
            密钥 · {{ row.id.slice(-8) }}
          </option>
        </select>
        <small>至少一把密钥；更换主密钥不会清空备用密钥。</small>
      </div>
      <button type="button" class="default-btn" :disabled="busy || discovering || !form.credential_ids.length" @click="discover">
        {{ discovering ? '正在获取…' : '获取服务模型列表' }}
      </button>
    </section>

    <section v-show="step === 2" class="ai-wizard__panel">
      <div v-for="group in PRESET_GROUPS" :key="group.key" class="ai-field">
        <span class="ai-field__label">{{ group.label }}</span>
        <select :value="selections[group.key].key" :aria-label="group.label" @change="onPreset(group.key, $event)">
          <option value="custom">自定义</option>
          <option v-for="option in group.options" :key="option.key" :value="option.key">{{ option.label }}</option>
        </select>
        <small>{{ selections[group.key].isCustom ? '手动调整后的组合显示为自定义' : group.description }}</small>
      </div>
      <details class="ai-wizard__advanced">
        <summary>手动调整参数（调整后预设显示为「自定义」）</summary>
        <label v-for="field in PARAM_FIELDS" :key="field" class="ai-field">
          {{ PARAM_LIMITS[field].label }}
          <select v-if="PARAM_LIMITS[field].options" :value="form.parameters[field] ?? ''"
            @change="onParamInput(field, $event)">
            <option value="">未设置</option>
            <option v-for="option in PARAM_LIMITS[field].options" :key="option" :value="option">{{ option }}</option>
          </select>
          <input v-else-if="PARAM_LIMITS[field].boolean" type="checkbox"
            :checked="Boolean(form.parameters[field])" @change="onParamInput(field, { target: { value: $event.target.checked } })">
          <input v-else type="number" :min="PARAM_LIMITS[field].min" :max="PARAM_LIMITS[field].max"
            :step="PARAM_LIMITS[field].step" :value="form.parameters[field] ?? ''" @input="onParamInput(field, $event)">
          <small v-if="PARAM_LIMITS[field].hint">{{ PARAM_LIMITS[field].hint }}</small>
        </label>
      </details>
    </section>

    <section v-show="step === 3" class="ai-wizard__panel">
      <p>确认信息后执行连接检测；检测通过即可保存草稿。</p>
      <ul class="ai-wizard__summary">
        <li>显示名称：{{ form.name || '未填写' }}</li>
        <li>连接服务：{{ providers.find(item => item.id === form.provider_id)?.name || '未选择' }}</li>
        <li>上游模型：{{ form.upstream_id || '未填写' }}</li>
        <li>访问密钥：{{ form.credential_ids.length }} 把（主：{{ form.credential_ids[0] ? '密钥 · ' + form.credential_ids[0].slice(-8) : '未选择' }}）</li>
        <li>调用参数：{{ selections.answerStyle.label }} / {{ selections.detailLevel.label }} / {{ selections.waiting.label }}</li>
      </ul>
      <div class="ai-wizard__probe">
        <button type="button" class="default-btn" :disabled="busy || probing || !isEditing" @click="probe">
          {{ probing ? '检测中…' : '连接检测' }}
        </button>
        <AiStatusChip v-if="probeResult" :label="probeResult.ok ? '检测通过' : '检测失败'"
          :tone="probeResult.ok ? 'success' : 'danger'" />
        <small v-if="!isEditing">保存草稿后才能执行连接检测。</small>
      </div>
    </section>

    <div class="ai-wizard__footer">
      <button type="button" class="default-btn" :disabled="step === 0" @click="back">上一步</button>
      <button v-if="step < steps.length - 1" type="button" class="primary-btn" :disabled="!stepValid" @click="next">下一步</button>
      <button v-else type="submit" class="primary-btn" :disabled="busy || !canSubmit">保存模型草稿</button>
      <button type="button" class="default-btn" :disabled="busy" @click="emit('cancel')">取消</button>
    </div>
  </form>
</template>

<style scoped>
.ai-wizard { display: grid; gap: var(--admin-space-4); }
.ai-wizard__steps { display: flex; flex-wrap: wrap; gap: var(--admin-space-2); list-style: none; margin: 0; padding: 0; }
.ai-wizard__step button {
  display: inline-flex; align-items: center; gap: var(--admin-space-1);
  border: 1px solid var(--admin-border); border-radius: 999px; background: var(--admin-surface-solid);
  padding: var(--admin-space-1) var(--admin-space-3); font-size: 13px; color: var(--admin-muted); cursor: pointer;
  transition: color var(--admin-motion-fast) var(--admin-ease), border-color var(--admin-motion-fast) var(--admin-ease);
}
.ai-wizard__step.is-active button { color: var(--admin-primary-solid); border-color: var(--admin-primary-solid); }
.ai-wizard__step.is-done button { color: var(--admin-success-solid); }
.ai-wizard__step button:disabled { cursor: default; opacity: .6; }
.ai-wizard__step-no { font-weight: 600; }
.ai-wizard__panel { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: var(--admin-space-3); align-items: end; }
.ai-field { display: grid; gap: var(--admin-space-1); font-size: 13px; }
.ai-field__label { color: var(--admin-ink); }
.ai-field small { color: var(--admin-muted); }
.ai-check { display: flex; gap: var(--admin-space-2); align-items: center; font-size: 13px; }
.ai-field--full { grid-column: 1 / -1; }
.ai-cap-rows { display: flex; flex-wrap: wrap; gap: var(--admin-space-3); }
.ai-cred-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--admin-space-1); }
.ai-cred-list li {
  display: flex; justify-content: space-between; align-items: center; gap: var(--admin-space-2);
  border: 1px solid var(--admin-border); border-radius: 8px; padding: var(--admin-space-1) var(--admin-space-2); font-size: 12px;
}
.ai-cred-list__ops { display: inline-flex; gap: var(--admin-space-1); }
.ai-wizard__advanced { grid-column: 1 / -1; }
.ai-wizard__summary { margin: 0; padding-left: 18px; font-size: 13px; display: grid; gap: var(--admin-space-1); }
.ai-wizard__probe { display: flex; align-items: center; gap: var(--admin-space-2); }
.ai-wizard__footer { display: flex; gap: var(--admin-space-2); }
.link-btn { color: var(--admin-primary-solid); border: 0; background: transparent; cursor: pointer; padding: 2px 4px; font-size: 12px; }
input:not([type=checkbox]), select {
  border: 1px solid var(--admin-border); border-radius: 8px; padding: 6px 9px; background: var(--admin-surface-solid); color: inherit;
  transition: border-color var(--admin-motion-fast) var(--admin-ease);
}
input:not([type=checkbox]):focus, select:focus { border-color: var(--admin-primary-solid); }
</style>
