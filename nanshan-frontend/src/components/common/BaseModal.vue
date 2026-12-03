<script setup>
import { computed, onBeforeUnmount, watch } from 'vue'

const props = defineProps({
  visible: { type: Boolean, required: true },
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  badge: { type: String, default: '' },
  size: {
    type: String,
    default: 'md',
    validator: (v) => ['sm', 'md', 'lg', 'xl'].includes(v),
  },
  width: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  closeOnMask: { type: Boolean, default: true },
  closeOnEsc: { type: Boolean, default: true },
  showClose: { type: Boolean, default: true },
  bodyClass: { type: [String, Object, Array], default: '' },
})

const emit = defineEmits(['close', 'update:visible'])

const dialogStyle = computed(() => (props.width ? { maxWidth: props.width } : undefined))

function handleClose() {
  if (props.busy) return
  emit('update:visible', false)
  emit('close')
}

function handleMaskClick() {
  if (!props.closeOnMask || props.busy) return
  handleClose()
}

function onKeydown(event) {
  if (event.key === 'Escape' && props.closeOnEsc && !props.busy) {
    event.preventDefault()
    handleClose()
  }
}

watch(
  () => props.visible,
  (open) => {
    if (typeof window === 'undefined') return
    if (open) {
      window.addEventListener('keydown', onKeydown)
    } else {
      window.removeEventListener('keydown', onKeydown)
    }
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('keydown', onKeydown)
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="bm-fade">
      <div
        v-if="visible"
        class="bm-backdrop"
        @click.self="handleMaskClick"
      >
        <section
          class="bm-dialog"
          :class="`bm-size-${size}`"
          :style="dialogStyle"
          role="dialog"
          aria-modal="true"
          :aria-label="title || '弹窗'"
        >
          <header class="bm-header">
            <slot name="header">
              <div class="bm-header-main">
                <div class="bm-title-row">
                  <h2 v-if="title" class="bm-title">{{ title }}</h2>
                  <span v-if="badge" class="bm-badge">{{ badge }}</span>
                  <slot name="title-extra" />
                </div>
                <p v-if="subtitle" class="bm-subtitle">{{ subtitle }}</p>
              </div>
            </slot>
            <button
              v-if="showClose"
              type="button"
              class="bm-close"
              aria-label="关闭"
              :disabled="busy"
              @click="handleClose"
            >
              <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
                <path d="M5 5l10 10M15 5 5 15" />
              </svg>
            </button>
          </header>

          <div class="bm-body" :class="bodyClass">
            <slot />
          </div>

          <footer v-if="$slots.footer" class="bm-footer">
            <slot name="footer" />
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
