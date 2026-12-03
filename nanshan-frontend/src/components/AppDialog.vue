<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

import {
  cancelDialog,
  dialogState,
  submitDialog,
} from '../utils/appDialog.js'

const isPrompt = computed(() => dialogState.type === 'prompt')
const isAlert = computed(() => dialogState.type === 'alert')
const isProgress = computed(() => dialogState.type === 'progress')
const confirmClass = computed(() => (
  dialogState.tone === 'danger' ? 'app-dialog-confirm danger' : 'app-dialog-confirm'
))

// 用 scoped ref 取代 document.querySelector，避免全局查询误伤其他弹窗。
const dialogRef = ref(null)
let lastFocusedElement = null

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'textarea:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',')

function getFocusable() {
  const root = dialogRef.value
  if (!root) return []
  return Array.from(root.querySelectorAll(FOCUSABLE_SELECTOR))
}

function focusFirst() {
  const nodes = getFocusable()
  // prompt 优先聚焦输入框，其余聚焦确认按钮（如存在）。
  if (isPrompt.value) {
    const textarea = nodes.find((n) => n.tagName === 'TEXTAREA')
    if (textarea) {
      textarea.focus()
      return
    }
  }
  const target = nodes.find((n) => n.classList.contains('app-dialog-confirm')) || nodes[0]
  if (target) target.focus()
}

watch(() => dialogState.visible, (visible) => {
  if (visible) {
    // 记录触发元素，关闭后归还焦点。
    lastFocusedElement = document.activeElement
    window.addEventListener('keydown', onKeydown)
    nextTick(() => {
      focusFirst()
    })
    return
  }
  window.removeEventListener('keydown', onKeydown)
  // 归还焦点到触发元素，便于键盘用户继续操作。
  if (lastFocusedElement && typeof lastFocusedElement.focus === 'function') {
    nextTick(() => {
      try {
        lastFocusedElement.focus()
      } catch {
        // ignore
      }
    })
    lastFocusedElement = null
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})

const onKeydown = (event) => {
  if (event.key === 'Escape') {
    // 进度弹窗不可中断；alert 也不允许 ESC 关闭。
    if (!isAlert.value && !isProgress.value) {
      event.preventDefault()
      cancelDialog()
    }
    return
  }
  if (event.key === 'Tab') {
    // 焦点陷阱：在弹窗内循环，不外泄到背景。
    const nodes = getFocusable()
    if (!nodes.length) {
      event.preventDefault()
      return
    }
    const first = nodes[0]
    const last = nodes[nodes.length - 1]
    const active = document.activeElement
    if (event.shiftKey) {
      if (active === first || !dialogRef.value?.contains(active)) {
        event.preventDefault()
        last.focus()
      }
    } else {
      if (active === last || !dialogRef.value?.contains(active)) {
        event.preventDefault()
        first.focus()
      }
    }
  }
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="dialogState.visible"
      class="app-dialog-mask"
      @click.self="!isProgress && cancelDialog()"
    >
      <section
        ref="dialogRef"
        class="app-dialog"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="'app-dialog-title'"
      >
        <header class="app-dialog-header">
          <h2 id="app-dialog-title">{{ dialogState.title }}</h2>
          <button
            v-if="!isProgress"
            type="button"
            class="app-dialog-close"
            aria-label="关闭"
            @click="cancelDialog"
          >
            <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
              <path d="M5 5l10 10M15 5 5 15" />
            </svg>
          </button>
        </header>

        <div class="app-dialog-body">
          <p v-if="dialogState.message">{{ dialogState.message }}</p>
          <div v-if="isProgress" class="app-dialog-progress" role="progressbar" :aria-valuenow="dialogState.percent" aria-valuemin="0" aria-valuemax="100">
            <div class="app-dialog-progress-track">
              <div class="app-dialog-progress-bar" :style="{ width: dialogState.percent + '%' }" />
            </div>
            <p class="app-dialog-progress-meta">{{ dialogState.percent }}%{{ dialogState.detail ? ` · ${dialogState.detail}` : '' }}</p>
          </div>
          <textarea
            v-if="isPrompt"
            v-model="dialogState.inputValue"
            :placeholder="dialogState.inputPlaceholder"
            rows="4"
            @keydown.enter.ctrl="submitDialog"
          />
          <p
            v-if="dialogState.error"
            class="app-dialog-error"
          >
            {{ dialogState.error }}
          </p>
        </div>

        <footer v-if="!isProgress" class="app-dialog-footer">
          <button
            v-if="!isAlert"
            type="button"
            class="app-dialog-cancel"
            @click="cancelDialog"
          >
            {{ dialogState.cancelText }}
          </button>
          <button
            type="button"
            :class="confirmClass"
            @click="submitDialog"
          >
            {{ dialogState.confirmText }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.app-dialog-mask {
  position: fixed;
  z-index: 2400;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 20px;
  background: rgba(10, 22, 48, 0.44);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
}

.app-dialog {
  width: min(460px, 100%);
  overflow: hidden;
  border: 1px solid #dbe7fb;
  border-radius: 20px;
  background: #ffffff;
  color: #101d3b;
  box-shadow:
    0 24px 60px -12px rgba(10, 28, 69, 0.24),
    0 4px 16px -4px rgba(10, 28, 69, 0.08);
}

.app-dialog-header,
.app-dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.app-dialog-header {
  padding: 18px 24px;
  border-bottom: 1px solid #e2ecfc;
  background: linear-gradient(115deg, #f8fbff 0%, #eef5ff 100%);
}

.app-dialog-header h2 {
  margin: 0;
  color: #101d3b;
  font-size: 17px;
  font-weight: 700;
}

.app-dialog-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 10px;
  background: transparent;
  color: #5a7194;
  cursor: pointer;
  transition: background-color 0.18s ease, color 0.18s ease, border-color 0.18s ease;
}

.app-dialog-close:hover {
  border-color: #d6e4fa;
  background: #ffffff;
  color: #101d3b;
}

.app-dialog-body {
  padding: 22px 24px;
}

.app-dialog-body > p:first-child {
  margin: 0;
  color: #243858;
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
}

.app-dialog-body textarea {
  box-sizing: border-box;
  width: 100%;
  min-height: 96px;
  margin-top: 12px;
  padding: 10px 12px;
  resize: vertical;
  border: 1px solid #d5e2f5;
  border-radius: 10px;
  background: #fbfdff;
  color: #101d3b;
  font-size: 14px;
  outline: none;
  transition: border-color 0.16s ease, background-color 0.16s ease, box-shadow 0.16s ease;
}

.app-dialog-body textarea:focus {
  border-color: #1677ff;
  background: #ffffff;
  box-shadow: 0 0 0 3px rgba(22, 119, 255, 0.14);
}

.app-dialog-error {
  margin: 10px 0 0;
  color: #dc2626;
  font-size: 13px;
}

.app-dialog-footer {
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 24px;
  border-top: 1px solid #e6eefb;
  background: #f8fbff;
}

.app-dialog-footer button {
  min-width: 88px;
  height: 38px;
  padding: 0 18px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
}

.app-dialog-cancel {
  border: 1px solid #cbd9f0;
  background: #ffffff;
  color: #334a6e;
}

.app-dialog-cancel:hover {
  border-color: #93b5eb;
  background: #f3f8ff;
  color: #101d3b;
}

.app-dialog-confirm {
  border: 0;
  background: linear-gradient(135deg, #1690ff 0%, #0a66f5 100%);
  color: #ffffff;
  font-weight: 600;
  box-shadow: 0 4px 12px rgba(10, 102, 245, 0.25);
}

.app-dialog-confirm.danger {
  background: linear-gradient(135deg, #f43f5e 0%, #dc2626 100%);
  box-shadow: 0 4px 12px rgba(220, 38, 38, 0.22);
}

.app-dialog-progress {
  margin-top: 16px;
}

.app-dialog-progress-track {
  height: 10px;
  overflow: hidden;
  border-radius: 999px;
  background: #e8eef6;
}

.app-dialog-progress-bar {
  height: 100%;
  border-radius: inherit;
  background: #1677ff;
  transition: width .2s ease;
}

.app-dialog-progress-meta {
  margin: 10px 0 0;
  color: #66778b;
  font-size: 13px;
  line-height: 1.5;
  word-break: break-all;
}
</style>
