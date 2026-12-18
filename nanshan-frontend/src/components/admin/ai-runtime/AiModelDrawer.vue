<script setup>
/**
 * P10-R2：模型新增 / 编辑 Drawer 容器。
 * 业务逻辑完全复用 AiModelWizard（四步向导、自动 ID、多密钥顺序、参数预设、检测）；
 * 本组件只负责：抽屉外壳、焦点管理、未保存确认、滚动区域、关闭清理。
 */
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import AiModelWizard from './AiModelWizard.vue'

const props = defineProps({
  modelValue: { type: Object, default: null },
  providers: { type: Array, default: () => [] },
  credentials: { type: Array, default: () => [] },
  createModelDraft: { type: Function, required: true },
  discoverModels: { type: Function, required: true },
  probeModel: { type: Function, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['save', 'cancel'])

const open = ref(true)
const panel = ref(null)
const wizardRef = ref(null)
const dirty = ref(false)
const confirmClose = ref(false)
const previouslyFocused = ref(null)

function requestClose(force = false) {
  if (!force && dirty.value) {
    confirmClose.value = true
    return
  }
  open.value = false
  emit('cancel')
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    requestClose()
  }
  // 焦点锁在 Drawer 内
  if (event.key === 'Tab' && panel.value) {
    const focusables = [...panel.value.querySelectorAll('button, a[href], input, select, textarea')]
      .filter((el) => !el.disabled && el.offsetParent !== null)
    if (!focusables.length) return
    const first = focusables[0]
    const last = focusables[focusables.length - 1]
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }
}

onMounted(async () => {
  previouslyFocused.value = document.activeElement
  document.addEventListener('keydown', onKeydown)
  await nextTick()
  panel.value?.querySelector('input, button')?.focus()
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  previouslyFocused.value?.focus?.()
})

// 向导内的表单改动通过 DOM 输入事件标记 dirty（不侵入原业务逻辑）
watch(open, async (value) => {
  if (value) { await nextTick(); panel.value?.addEventListener('input', markDirty); panel.value?.addEventListener('change', markDirty) }
})
function markDirty() { dirty.value = true }

function onSave(value) {
  dirty.value = false
  emit('save', value)
}
</script>

<template>
  <div class="ai-drawer-backdrop" @mousedown.self="requestClose()">
    <section ref="panel" class="ai-drawer" role="dialog" aria-modal="true" aria-label="模型设置">
      <header class="ai-drawer__head">
        <h2>{{ modelValue ? '编辑模型' : '添加模型' }}</h2>
        <button class="aim-btn aim-btn--ghost aim-btn--sm" aria-label="关闭" @click="requestClose()">关闭</button>
      </header>
      <div class="ai-drawer__body">
        <AiModelWizard
          ref="wizardRef"
          :model-value="modelValue"
          :providers="providers"
          :credentials="credentials"
          :create-model-draft="createModelDraft"
          :discover-models="discoverModels"
          :probe-model="probeModel"
          :busy="busy"
          @save="onSave"
          @cancel="requestClose(true)"
        />
        <p class="ai-card__hint" style="margin-top: 12px">保存后仅更新草稿；检测通过并发布后才会影响线上服务。</p>
      </div>
      <footer v-if="confirmClose" class="ai-drawer__foot">
        <span class="ai-feedback ai-feedback--warning">有未保存的修改，确认关闭？</span>
        <span class="ai-drawer__foot-ops">
          <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="confirmClose = false">继续编辑</button>
          <button class="aim-btn aim-btn--danger aim-btn--sm" @click="requestClose(true)">放弃修改</button>
        </span>
      </footer>
    </section>
  </div>
</template>

<style scoped>
/* 向导自带的操作区固定在 Drawer 滚动容器底部，避免长表单滚动时操作按钮消失 */
.ai-drawer__body :deep(.ai-wizard__footer) {
  position: sticky;
  bottom: -20px;
  z-index: 2;
  margin: 16px -20px -20px;
  padding: 12px 20px;
  background: var(--aim-surface, #fff);
  border-top: 1px solid var(--aim-line, #e5eaf0);
  box-shadow: 0 -4px 12px rgba(15, 23, 42, .04);
}
</style>
