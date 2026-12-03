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
        operation: adminStepUpState.operation,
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
        operation: adminStepUpState.operation,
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
  <BaseModal
    :visible="adminStepUpState.visible"
    :title="adminStepUpState.title"
    :subtitle="adminStepUpState.description"
    size="sm"
    :busy="submitting"
    @close="cancelAdminStepUp()"
  >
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

    <template #footer>
      <button type="button" class="btn-cancel" :disabled="submitting" @click="cancelAdminStepUp()">取消</button>
      <button
        type="button"
        class="btn-primary"
        :disabled="submitting || loadingMethods || allowedMethods.length === 0"
        @click="submitVerify"
      >
        {{ submitting ? '验证中…' : '确认验证并继续' }}
      </button>
    </template>
  </BaseModal>
</template>

<style scoped>
.stepup-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #536a8e;
  background: #f5f9ff;
  border: 1px solid #e2ecfc;
  padding: 9px 12px;
  border-radius: 10px;
  margin-bottom: 14px;
}
.method-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.method-tab {
  padding: 6px 13px;
  border-radius: 8px;
  border: 1px solid #cbd9f0;
  background: #fff;
  color: #334a6e;
  font-size: 12px;
  cursor: pointer;
}
.method-tab.active {
  border-color: #1677ff;
  background: #eaf3ff;
  color: #0b5ed7;
  font-weight: 600;
}
.field-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}
.otp-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}
.btn-secondary {
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  border: 1px solid #cbd9f0;
  background: #fff;
  color: #334a6e;
  font-size: 13px;
  cursor: pointer;
}
.masked-hint {
  font-size: 12px;
  color: #059669;
}
.stepup-error {
  margin-top: 8px;
  padding: 9px 12px;
  border-radius: 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 12px;
}
.stepup-loading {
  padding: 16px 0;
  text-align: center;
  font-size: 13px;
  color: #64748b;
}
</style>
