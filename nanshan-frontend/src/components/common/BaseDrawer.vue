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
    validator: (v) => ['sm', 'md', 'lg'].includes(v),
  },
  width: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  closeOnMask: { type: Boolean, default: true },
  closeOnEsc: { type: Boolean, default: true },
  bodyClass: { type: [String, Object, Array], default: '' },
})

const emit = defineEmits(['close', 'update:visible'])

const drawerStyle = computed(() => (props.width ? { maxWidth: props.width } : undefined))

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
    <Transition name="bd-slide">
      <div
        v-if="visible"
        class="bd-backdrop"
        @click.self="handleMaskClick"
      >
        <aside
          class="bd-drawer"
          :class="`bd-size-${size}`"
          :style="drawerStyle"
          role="dialog"
          aria-modal="true"
          :aria-label="title || '详情抽屉'"
        >
          <header class="bd-header">
            <slot name="header">
              <div class="bd-header-main">
                <div class="bd-title-row">
                  <h2 v-if="title" class="bd-title">{{ title }}</h2>
                  <span v-if="badge" class="bd-badge">{{ badge }}</span>
                  <slot name="title-extra" />
                </div>
                <p v-if="subtitle" class="bd-subtitle">{{ subtitle }}</p>
              </div>
            </slot>
            <button
              type="button"
              class="bd-close"
              aria-label="关闭"
              :disabled="busy"
              @click="handleClose"
            >
              <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
                <path d="M5 5l10 10M15 5 5 15" />
              </svg>
            </button>
          </header>

          <div class="bd-body" :class="bodyClass">
            <slot />
          </div>

          <footer v-if="$slots.footer" class="bd-footer">
            <slot name="footer" />
          </footer>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>
