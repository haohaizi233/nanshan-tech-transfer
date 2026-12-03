<script setup>
import { ref, computed, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api } from '../../api/client'
import { useAuthStore } from '../../stores/auth'
import { validateEmail, validatePhone } from '../../utils/contactValidation.js'
import { alertDialog } from '../../utils/appDialog.js'

defineProps({
  collapsed: {
    type: Boolean,
    default: false
  },
  notification: { type: Object, default: () => ({ total: 0 }) }
})

const emit = defineEmits(['toggle'])

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const showUserMenu = ref(false)

const displayName = computed(() => authStore.displayName)

const breadcrumb = computed(() => {
  return {
    parent:
      route.meta.parent ||
      '首页',

    name:
      route.meta.title ||
      '数据概览'
  }
})

const toggleUserMenu = () => {
  showUserMenu.value = !showUserMenu.value
}

const logout = async () => {
  showUserMenu.value = false
  await authStore.logout()
  router.push('/login')
}

const profileVisible = ref(false)
const passwordVisible = ref(false)
const profileLoading = ref(false)
const profileSaving = ref(false)
const profileError = ref('')
const passwordError = ref('')
const passwordSaving = ref(false)

const profileForm = reactive({
  userNo: '',
  displayName: '',
  phone: '',
  email: '',
  wechat: '',
  roles: '',
  version: 1,
})

const passwordForm = reactive({
  currentPassword: '',
  newPassword: '',
  confirmPassword: '',
})

const openProfile = async () => {
  showUserMenu.value = false
  profileVisible.value = true
  profileError.value = ''
  profileLoading.value = true
  try {
    const data = await api('/me')
    profileForm.userNo = data.userNo || ''
    profileForm.displayName = data.displayName || ''
    profileForm.phone = data.phone || ''
    profileForm.email = data.email || ''
    profileForm.wechat = data.wechat || ''
    profileForm.roles = (data.roles || []).join('、')
    profileForm.version = data.version || 1
  } catch (err) {
    profileError.value = err.message || '加载个人信息失败'
  } finally {
    profileLoading.value = false
  }
}

const saveProfile = async () => {
  const phoneCheck = validatePhone(profileForm.phone, { required: false })
  if (!phoneCheck.ok) {
    profileError.value = phoneCheck.message
    return
  }
  const emailCheck = validateEmail(profileForm.email, { required: false })
  if (!emailCheck.ok) {
    profileError.value = emailCheck.message
    return
  }
  profileSaving.value = true
  profileError.value = ''
  try {
    const data = await api('/me/profile', {
      method: 'PATCH',
      body: {
        version: profileForm.version,
        displayName: profileForm.displayName.trim() || undefined,
        phone: phoneCheck.value || undefined,
        email: emailCheck.value || undefined,
        wechat: profileForm.wechat.trim() || undefined,
      },
    })
    authStore.setUser(data)
    profileVisible.value = false
    await alertDialog({ title: '已保存', message: '个人信息已更新' })
  } catch (err) {
    profileError.value = err.message || '保存失败'
  } finally {
    profileSaving.value = false
  }
}

const openPassword = () => {
  showUserMenu.value = false
  passwordVisible.value = true
  passwordError.value = ''
  passwordForm.currentPassword = ''
  passwordForm.newPassword = ''
  passwordForm.confirmPassword = ''
}

const goSecurity = () => {
  showUserMenu.value = false
  router.push('/admin/security')
}

const savePassword = async () => {
  if (passwordSaving.value) return
  if (!passwordForm.currentPassword) {
    passwordError.value = '请填写当前密码'
    return
  }
  if (passwordForm.newPassword.length < 8 || passwordForm.newPassword.length > 128) {
    passwordError.value = '新密码长度须为 8—128 位'
    return
  }
  if (passwordForm.newPassword !== passwordForm.confirmPassword) {
    passwordError.value = '两次输入的新密码不一致'
    return
  }
  passwordSaving.value = true
  passwordError.value = ''
  try {
    await api('/me/password', {
      method: 'POST',
      body: {
        currentPassword: passwordForm.currentPassword,
        newPassword: passwordForm.newPassword,
      },
    })
    passwordVisible.value = false
    await alertDialog({ title: '密码已修改', message: '密码已更新，所有现有会话已安全失效，请重新登录' })
    await authStore.logout()
    router.push('/login')
  } catch (err) {
    passwordError.value = err.message || '修改密码失败'
  } finally {
    passwordSaving.value = false
  }
}
</script>

<template>
  <header class="admin-header">
    <div class="header-left">
      <button
        class="hamburger-button"
        type="button"
        @click="emit('toggle')"
      >
        <span></span>
        <span></span>
        <span></span>
      </button>

      <div class="breadcrumb">
        <RouterLink v-if="route.name === 'system-integrations'" class="breadcrumb-main" to="/admin/system/overview">
          {{ breadcrumb.parent }}
        </RouterLink>
        <span v-else class="breadcrumb-main">
          {{ breadcrumb.parent }}
        </span>

        <span class="separator">
          /
        </span>

        <span class="breadcrumb-sub">
          {{ breadcrumb.name }}
        </span>
      </div>
    </div>

    <div class="header-right">
      <button
        type="button"
        class="notification-button"
        title="待办通知"
        @click="router.push('/admin/logs')"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
        >
          <path
            d="M18 8a6 6 0 1 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"
          />

          <path d="M10 21h4" />
        </svg>
        <span v-if="notification.total" class="notification-count">{{ notification.total > 99 ? '99+' : notification.total }}</span>
      </button>

      <div class="vertical-line"></div>

      <div class="user-area">
        <button
          type="button"
          class="user-button"
          @click="toggleUserMenu"
        >
          <div class="avatar">
            <div class="avatar-head"></div>
            <div class="avatar-body"></div>
          </div>

          <span class="username">
            {{ displayName }}
          </span>

          <span
            class="arrow"
            :class="{ open: showUserMenu }"
          ></span>
        </button>

        <div
          v-if="showUserMenu"
          class="user-dropdown"
        >
          <button
            type="button"
            @click="openProfile"
          >
            个人信息
          </button>

          <button
            type="button"
            @click="openPassword"
          >
            修改密码
          </button>

          <button
            type="button"
            @click="goSecurity"
          >
            安全中心
          </button>

          <div class="dropdown-line"></div>

          <button
            type="button"
            class="logout-button"
            @click="logout"
          >
            退出登录
          </button>
        </div>
      </div>
    </div>
  </header>

  <BaseModal
    :visible="profileVisible"
    title="个人信息"
    size="sm"
    :busy="profileSaving"
    @close="profileVisible = false"
  >
    <p v-if="profileLoading" class="account-hint">加载中…</p>
    <p v-else-if="profileError" class="account-error">{{ profileError }}</p>
    <div v-else class="account-form">
      <label>用户编号<input :value="profileForm.userNo" disabled /></label>
      <label>角色<input :value="profileForm.roles" disabled /></label>
      <label>姓名<input v-model="profileForm.displayName" placeholder="请输入姓名" /></label>
      <label>手机号<input v-model="profileForm.phone" placeholder="11位手机号" /></label>
      <label>邮箱<input v-model="profileForm.email" placeholder="请输入邮箱" /></label>
      <label>微信<input v-model="profileForm.wechat" placeholder="请输入微信号" /></label>
    </div>
    <template #footer>
      <button type="button" class="ghost-btn" :disabled="profileSaving" @click="profileVisible = false">取消</button>
      <button type="button" class="primary-btn" :disabled="profileLoading || profileSaving" @click="saveProfile">
        {{ profileSaving ? '保存中…' : '保存' }}
      </button>
    </template>
  </BaseModal>

  <BaseModal
    :visible="passwordVisible"
    title="修改密码"
    size="sm"
    :busy="passwordSaving"
    @close="passwordVisible = false"
  >
    <p v-if="passwordError" class="account-error" role="alert">{{ passwordError }}</p>
    <div class="account-form">
      <label>当前密码<input v-model="passwordForm.currentPassword" :disabled="passwordSaving" type="password" autocomplete="current-password" placeholder="请输入当前密码" /></label>
      <label>新密码<input v-model="passwordForm.newPassword" :disabled="passwordSaving" type="password" autocomplete="new-password" maxlength="128" placeholder="8—128 位" /></label>
      <label>确认新密码<input v-model="passwordForm.confirmPassword" :disabled="passwordSaving" type="password" autocomplete="new-password" maxlength="128" placeholder="再次输入新密码" /></label>
    </div>
    <template #footer>
      <button type="button" class="ghost-btn" :disabled="passwordSaving" @click="passwordVisible = false">取消</button>
      <button type="button" class="primary-btn" :disabled="passwordSaving" @click="savePassword">
        {{ passwordSaving ? '提交中…' : '确认修改' }}
      </button>
    </template>
  </BaseModal>
</template>

<style scoped>
.admin-header {
  position: sticky;
  z-index: 50;
  top: 0;

  display: flex;
  align-items: center;
  justify-content: space-between;

  height: 74px;

  padding: 0 34px;

  border-bottom: 1px solid #edf1f6;

  background: #ffffff;
}

.header-left {
  display: flex;
  align-items: center;
}

.hamburger-button {
  display: flex;
  flex-direction: column;
  justify-content: space-between;

  width: 25px;
  height: 21px;

  margin-right: 28px;
  padding: 1px 0;

  border: 0;
  background: transparent;
}

.hamburger-button span {
  display: block;

  width: 21px;
  height: 2px;

  border-radius: 2px;

  background: #26384e;
}

.breadcrumb {
  display: flex;
  align-items: center;
  gap: 15px;

  font-size: 17px;
}

.breadcrumb-main {
  color: #1f2938;
  font-weight: 700;
}

.separator {
  color: #bdc5d0;
}

.breadcrumb-sub {
  color: #98a3b3;
}

.header-right {
  display: flex;
  align-items: center;
}

.notification-button {
  position: relative;

  width: 36px;
  height: 36px;

  padding: 6px;

  border: 0;

  background: transparent;

  color: #27394e;
}

.notification-button svg {
  width: 24px;
  height: 24px;

  stroke-width: 1.8;
}

.notification-count {
  position: absolute;
  right: -3px;
  top: -4px;

  display: flex;
  align-items: center;
  justify-content: center;

  min-width: 20px;
  height: 20px;

  padding: 0 5px;

  border: 2px solid white;
  border-radius: 12px;

  background: #ff3f4b;

  color: white;

  font-size: 10px;
  font-weight: 700;
}

.vertical-line {
  width: 1px;
  height: 28px;

  margin: 0 19px;

  background: #e6ebf1;
}

.user-area {
  position: relative;
}

.user-button {
  display: flex;
  align-items: center;

  border: 0;
  background: transparent;
}

.avatar {
  position: relative;

  width: 38px;
  height: 38px;

  overflow: hidden;

  border: 2px solid #ddecf8;
  border-radius: 50%;

  background:
    linear-gradient(
      180deg,
      #cbeeff,
      #79bddf
    );
}

.avatar-head {
  position: absolute;

  left: 12px;
  top: 6px;

  width: 11px;
  height: 12px;

  border-radius: 50%;

  background: #33485a;
}

.avatar-body {
  position: absolute;

  left: 8px;
  bottom: 2px;

  width: 19px;
  height: 17px;

  border-radius: 12px 12px 4px 4px;

  background: #26394b;
}

.username {
  margin-left: 12px;

  color: #273345;

  font-size: 15px;
  font-weight: 600;
}

.arrow {
  width: 7px;
  height: 7px;

  margin-left: 10px;
  margin-top: -4px;

  border-right: 1.5px solid #6f7a89;
  border-bottom: 1.5px solid #6f7a89;

  transform: rotate(45deg);

  transition: transform 0.2s;
}

.arrow.open {
  margin-top: 4px;
  transform: rotate(225deg);
}

.user-dropdown {
  position: absolute;

  right: 0;
  top: 50px;

  width: 140px;

  padding: 7px;

  border: 1px solid #e5eaf1;
  border-radius: 7px;

  background: white;

  box-shadow:
    0 10px 30px rgba(43, 63, 86, 0.12);
}

.user-dropdown button {
  width: 100%;
  height: 38px;

  padding: 0 12px;

  border: 0;
  border-radius: 5px;

  background: transparent;

  color: #4a5667;

  text-align: left;
}

.user-dropdown button:hover {
  background: #f4f7fb;
}

.dropdown-line {
  height: 1px;

  margin: 5px 0;

  background: #edf0f4;
}

.user-dropdown .logout-button {
  color: #f0525d;
}

.account-form {
  display: grid;
  gap: 14px;
}

.account-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.account-hint,
.account-error {
  margin: 0 0 12px;
  font-size: 13px;
}

.account-error {
  color: #dc2626;
}
:global(.admin-layout .admin-header) {
  height: 55px;
  border-bottom-color: #f0f5fe;
  background: radial-gradient(ellipse at 82% 0%, #cee3fd, transparent 45%),
    linear-gradient(100deg, #fafbff, #edf4ff);
  color: #12254d;
}

:global(.admin-layout .breadcrumb-main),
:global(.admin-layout .username) {
  color: #102047;
}

:global(.admin-layout .breadcrumb-sub) {
  color: #3d5278;
}

:global(.admin-layout .separator) {
  color: #8e9eb9;
}

:global(.admin-layout .hamburger-button) {
  height: 20px;
  margin-right: 38px;
}

:global(.admin-layout .hamburger-button span) {
  background: #142344;
}

:global(.admin-layout .hamburger-button span:nth-child(2)) {
  width: 14px;
}

:global(.admin-layout .notification-button) {
  color: #101f3f;
}

:global(.admin-layout .avatar) {
  width: 40px;
  height: 40px;
  border: 1px solid #8abbfd;
  background: linear-gradient(#dfefff, #b7d6f9);
}

:global(.admin-layout .avatar-head),
:global(.admin-layout .avatar-body) {
  background: #425b80;
}

:global(.admin-layout .avatar-body) {
  bottom: -1px;
  left: 7px;
  width: 24px;
  height: 16px;
}

</style>
