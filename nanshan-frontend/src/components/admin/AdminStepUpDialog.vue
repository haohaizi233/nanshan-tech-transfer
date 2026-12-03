<script setup>
import { ref, computed, watch } from 'vue'
import { api } from '../../api/client'
import { STEP_UP_METHOD_LABELS, sanitizeOtpCode } from '../../utils/emailSecurity'
import { adminStepUpState, resolveAdminStepUp, cancelAdminStepUp } from '../../utils/adminStepUp'

const loadingMethods = ref(false)
const availableMethods = ref([])
const selectedMethod = ref('password')
const currentPassword = ref('')
const challengeId = ref('')
const maskedDest = ref('')
const otpCode = ref('')
const sendingOtp = ref(false)
const submitting = ref(false)
const errorMsg = ref('')

const allowedMethods = computed(() =>
  availableMethods.value.filter((m) => m === 'password' || m === 'old_email_otp' || m === 'old_phone_otp')
)

async function loadMethods() {
  loadingMethods.value = true
  errorMsg.value = ''
  currentPassword.value = ''
  challengeId.value = ''
  maskedDest.value = ''
  otpCode.value = ''
  try {
    const sec = await api('/me/security')
    availableMethods.value = Array.isArray(sec?.stepUpMethods) ? sec.stepUpMethods : []
    const valid = allowedMethods.value
    selectedMethod.value = valid.includes('password') ? 'password' : valid[0] || 'password'
  } catch (err) {
    errorMsg.value = err?.message || '无法加载可用二次认证方式'
  } finally {
    loadingMethods.value = false
  }
}

watch(
  () => adminStepUpState.visible,
  (val) => {
    if (val) loadMethods()
  }
)

async function sendOtp() {
  if (sendingOtp.value) return
  sendingOtp.value = true
  errorMsg.value = ''
  try {
    const res = await api('/me/security/step-up/challenge', {
      method: 'POST',
      body: {
        purpose: adminStepUpState.purpose,
        method: selectedMethod.value,
        targetResource: adminStepUpState.targetResource,
        requestDigest: adminStepUpState.requestDigest || undefined,
      },
    })
    challengeId.value = res.challengeId
    maskedDest.value = res.maskedDestination || ''
  } catch (err) {
    errorMsg.value = err?.message || '发送验证码失败'
  } finally {
    sendingOtp.value = false
  }
}

async function submitVerify() {
  if (submitting.value) return
  errorMsg.value = ''
  if (selectedMethod.value === 'password' && !currentPassword.value) {
    errorMsg.value = '请输入当前登录密码'
    return
  }
  if (selectedMethod.value !== 'password' && (!challengeId.value || !otpCode.value)) {
    errorMsg.value = '请先获取并填写验证码'
    return
  }
  submitting.value = true
  try {
    const res = await api('/me/security/step-up/verify', {
      method: 'POST',
      body: {
        purpose: adminStepUpState.purpose,
        method: selectedMethod.value,
        currentPassword: selectedMethod.value === 'password' ? currentPassword.value : undefined,
        challengeId: selectedMethod.value !== 'password' ? challengeId.value : undefined,
        code: selectedMethod.value !== 'password' ? sanitizeOtpCode(otpCode.value) : undefined,
        targetResource: adminStepUpState.targetResource,
        requestDigest: adminStepUpState.requestDigest || undefined,
      },
    })
    currentPassword.value = ''
    otpCode.value = ''
    resolveAdminStepUp({ stepUpGrant: res.stepUpGrant, purpose: res.purpose })
  } catch (err) {
    errorMsg.value = err?.message || '二次认证校验失败'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div v-if="adminStepUpState.visible" class="stepup-backdrop" @click.self="cancelAdminStepUp()">
    <div class="stepup-modal" role="dialog" aria-modal="true" :aria-label="adminStepUpState.title">
      <div class="stepup-header">
        <h3>{{ adminStepUpState.title }}</h3>
        <button type="button" class="close-btn" @click="cancelAdminStepUp()">×</button>
      </div>
      <p class="stepup-desc">{{ adminStepUpState.description }}</p>
      <div class="stepup-meta">
        <span>操作类型：<code>{{ adminStepUpState.purpose }}</code></span>
        <span>目标对象：<code>{{ adminStepUpState.targetResource }}</code></span>
      </div>

      <div v-if="loadingMethods" class="stepup-loading">正在检查可用认证方式…</div>
      <div v-else-if="allowedMethods.length === 0" class="stepup-error">
        当前账号尚未配置登录密码或已验证安全手机/邮箱，无法完成高危操作二次认证。请先前往「账号安全」绑定凭据。
      </div>
      <div v-else class="stepup-body">
        <div class="method-tabs">
          <button
            v-for="m in allowedMethods"
            :key="m"
            type="button"
            class="method-tab"
            :class="{ active: selectedMethod === m }"
            @click="selectedMethod = m; errorMsg = ''"
          >
            {{ STEP_UP_METHOD_LABELS[m] || m }}
          </button>
        </div>

        <div v-if="selectedMethod === 'password'" class="field-group">
          <label>当前登录密码</label>
          <input
            v-model="currentPassword"
            type="password"
            placeholder="请输入当前账号密码"
            autocomplete="current-password"
            @keyup.enter="submitVerify"
          />
        </div>

        <div v-else class="field-group">
          <div class="otp-row">
            <button type="button" class="btn-secondary" :disabled="sendingOtp" @click="sendOtp">
              {{ sendingOtp ? '发送中…' : challengeId ? '重新发送验证码' : '获取验证码' }}
            </button>
            <span v-if="maskedDest" class="masked-hint">已发送至 {{ maskedDest }}</span>
          </div>
          <label>验证码</label>
          <input
            v-model="otpCode"
            type="text"
            inputmode="numeric"
            maxlength="8"
            placeholder="请输入 6 位验证码"
            @keyup.enter="submitVerify"
          />
        </div>

        <div v-if="errorMsg" class="stepup-error">{{ errorMsg }}</div>
      </div>

      <div class="stepup-footer">
        <button type="button" class="btn-cancel" @click="cancelAdminStepUp()">取消</button>
        <button
          type="button"
          class="btn-primary"
          :disabled="submitting || loadingMethods || allowedMethods.length === 0"
          @click="submitVerify"
        >
          {{ submitting ? '验证中…' : '确认验证并继续' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.stepup-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2200;
  background: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.stepup-modal {
  width: 100%;
  max-width: 440px;
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.25);
  padding: 20px 22px;
}
.stepup-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.stepup-header h3 {
  margin: 0;
  font-size: 16px;
  color: #0f172a;
}
.close-btn {
  border: none;
  background: none;
  font-size: 20px;
  cursor: pointer;
  color: #64748b;
}
.stepup-desc {
  margin: 0 0 10px;
  font-size: 13px;
  color: #475569;
}
.stepup-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #64748b;
  background: #f8fafc;
  padding: 8px 10px;
  border-radius: 8px;
  margin-bottom: 14px;
}
.method-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.method-tab {
  padding: 6px 12px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #fff;
  font-size: 12px;
  cursor: pointer;
}
.method-tab.active {
  border-color: #2563eb;
  background: #eff6ff;
  color: #1d4ed8;
  font-weight: 600;
}
.field-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}
.field-group label {
  font-size: 12px;
  color: #334155;
  font-weight: 500;
}
.field-group input {
  padding: 9px 11px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 13px;
}
.otp-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}
.masked-hint {
  font-size: 12px;
  color: #059669;
}
.stepup-error {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12px;
}
.stepup-loading {
  padding: 16px 0;
  text-align: center;
  font-size: 13px;
  color: #64748b;
}
.stepup-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 16px;
}
.btn-cancel,
.btn-secondary {
  padding: 8px 14px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #fff;
  font-size: 13px;
  cursor: pointer;
}
.btn-primary {
  padding: 8px 16px;
  border-radius: 8px;
  border: none;
  background: #2563eb;
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.btn-primary:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>
