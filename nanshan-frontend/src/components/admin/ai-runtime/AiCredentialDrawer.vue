<script setup>
/**
 * P10-R2：新增/更换密钥 Drawer。
 * 安全：明文只存在于组件内 ref；默认隐藏；关闭/保存后立即清理；不写 localStorage/sessionStorage。
 */
import { onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({
  providerName: { type: String, default: '' },
  previousId: { type: String, default: null },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['save', 'cancel'])

const secret = ref('')
const visible = ref(false)
const input = ref(null)

function close() {
  secret.value = ''
  visible.value = false
  emit('cancel')
}
function submit() {
  if (!secret.value.trim() || props.busy) return
  // 明文直接交给上层写请求；组件不保留副本
  emit('save', secret.value.trim())
  secret.value = ''
  visible.value = false
}
function onKeydown(event) { if (event.key === 'Escape') close() }
watch(input, (el) => el?.focus())
if (typeof window !== 'undefined') window.addEventListener('keydown', onKeydown)
onBeforeUnmount(() => {
  if (typeof window !== 'undefined') window.removeEventListener('keydown', onKeydown)
  secret.value = ''
})
</script>

<template>
  <div class="ai-drawer-backdrop" @mousedown.self="close()">
    <section class="ai-drawer" role="dialog" aria-modal="true" :aria-label="previousId ? '更换访问密钥' : '新增访问密钥'">
      <header class="ai-drawer__head">
        <h2>{{ previousId ? '更换访问密钥' : '新增访问密钥' }}</h2>
        <button class="aim-btn aim-btn--ghost aim-btn--sm" aria-label="关闭" @click="close">关闭</button>
      </header>
      <div class="ai-drawer__body">
        <p class="ai-card__hint">服务：{{ providerName }}</p>
        <p class="ai-card__hint">密钥仅在保存时提交一次；界面与日志只保留尾号与摘要，不显示完整内容。</p>
        <label class="ai-field">服务提供的访问密钥
          <span style="display:flex;gap:8px">
            <input ref="input" v-model="secret" :type="visible ? 'text' : 'password'" autocomplete="new-password" required maxlength="2048" placeholder="粘贴访问密钥">
            <button type="button" class="aim-btn aim-btn--secondary aim-btn--sm" @click="visible = !visible">{{ visible ? '隐藏' : '显示' }}</button>
          </span>
        </label>
        <p v-if="previousId" class="ai-feedback ai-feedback--info">更换后旧密钥链路会被新密钥接管；请完成检测并发布后才会影响线上。</p>
      </div>
      <footer class="ai-drawer__foot">
        <span class="ai-card__hint">保存后可在模型设置中选择并检测。</span>
        <span class="ai-drawer__foot-ops">
          <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="close">取消</button>
          <button class="aim-btn aim-btn--primary aim-btn--sm" :disabled="busy || !secret.trim()" @click="submit">验证身份并保存</button>
        </span>
      </footer>
    </section>
  </div>
</template>
