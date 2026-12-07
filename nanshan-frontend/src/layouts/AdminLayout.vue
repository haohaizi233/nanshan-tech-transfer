<script setup>
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, getSessionGeneration, getToken } from '../api/client'
import {
  adminPermissionContext,
  authorizationEpoch,
  canAdmin,
  clearAdminAccess,
  ensureAdminAccess,
  invalidateAdminAccess,
  refreshAdminAccess,
} from '../utils/adminAccess'
import { PERMISSION_STATES, canAccessAdminPath, firstAccessibleAdminPath } from '../utils/adminPermissions'

import AdminSidebar from '../components/layout/AdminSidebar.vue'
import AdminHeader from '../components/layout/AdminHeader.vue'
import AdminPageHeading from '../components/layout/AdminPageHeading.vue'
import AdminStepUpDialog from '../components/admin/AdminStepUpDialog.vue'
import './admin-theme.css'

const collapsed = ref(false)
const route = useRoute()
const router = useRouter()
const pageHeadings = {
  overview: { icon: 0, title: '数据概览', description: '查看平台核心指标和业务趋势' },
  achievements: { icon: 1, title: '成果管理', description: '检索、审核和维护平台科技成果' },
  requirements: { icon: 2, title: '需求管理', description: '查询和审核企业技术需求' },
  cooperation: { icon: 3, title: '合作对接管理', description: '处理对接申请和查看合作进度' },
  capital: { icon: 4, title: '资本对接管理', description: '维护资本资源和对接信息' },
  institutions: { icon: 5, title: '机构管理', description: '查看平台机构档案和运营状态' },
  'membership-review': { icon: 6, title: '机构认证审核', description: '查看和处理机构认证申请' },
  users: { icon: 7, title: '用户管理', description: '查找用户和管理账号状态' },
  logs: { icon: 11, title: '操作日志', description: '按时间、人员和操作类型查询审计记录' },
}
const heading = computed(() => pageHeadings[route.name])
const KEEP_ALIVE_NAMES = [
  'AchievementView',
  'RequirementView',
  'InstitutionView',
  'UserView',
  'CooperationView',
  'CapitalView',
]
const NOTIFICATION_POLL_MS = 20_000
const notification = ref({ total: 0, categories: {} })
let notificationTimer = null
let permissionsTimer = null
let notificationInFlight = false
let trailingNotificationRefresh = false
let notificationSeq = 0
let pollingGeneration = 0
let notificationFailStreak = 0
let notificationAbortController = null
let layoutDisposed = false

const canPollNotifications = () =>
  !layoutDisposed &&
  Boolean(getToken()) &&
  (canAdmin('business.read') || Boolean(adminPermissionContext.value.legacyOrganization))

const stopNotificationPolling = () => {
  pollingGeneration += 1
  if (notificationTimer) {
    clearTimeout(notificationTimer)
    notificationTimer = null
  }
  if (notificationAbortController) {
    notificationAbortController.abort()
    notificationAbortController = null
  }
}

const scheduleNotificationPoll = () => {
  if (notificationTimer) {
    clearTimeout(notificationTimer)
    notificationTimer = null
  }
  if (!canPollNotifications()) return
  if (typeof document !== 'undefined' && document.hidden) return
  const expectedPollGen = pollingGeneration
  const expectedSessionGen = getSessionGeneration()
  const delay = notificationFailStreak > 0
    ? Math.min(60_000, NOTIFICATION_POLL_MS * (2 ** Math.min(2, notificationFailStreak)))
    : NOTIFICATION_POLL_MS
  notificationTimer = setTimeout(() => {
    notificationTimer = null
    if (
      layoutDisposed ||
      expectedPollGen !== pollingGeneration ||
      expectedSessionGen !== getSessionGeneration() ||
      !canPollNotifications()
    ) {
      return
    }
    void refreshNotification().finally(() => {
      if (
        !layoutDisposed &&
        expectedPollGen === pollingGeneration &&
        expectedSessionGen === getSessionGeneration() &&
        canPollNotifications() &&
        (typeof document === 'undefined' || !document.hidden)
      ) {
        scheduleNotificationPoll()
      }
    })
  }, delay)
}

const refreshNotification = async () => {
  if (!canPollNotifications()) return
  if (notificationInFlight) {
    trailingNotificationRefresh = true
    return
  }
  notificationInFlight = true
  trailingNotificationRefresh = false
  const seq = ++notificationSeq
  const startSessionGen = getSessionGeneration()
  const startPollGen = pollingGeneration
  const ac = new AbortController()
  notificationAbortController = ac
  try {
    const next = await api('/admin/notifications/summary', {
      skipErrorToast: true,
      signal: ac.signal,
    })
    if (
      layoutDisposed ||
      seq !== notificationSeq ||
      startSessionGen !== getSessionGeneration() ||
      startPollGen !== pollingGeneration ||
      !getToken()
    ) {
      return
    }
    notificationFailStreak = 0
    if (next && JSON.stringify(next) !== JSON.stringify(notification.value)) {
      notification.value = next
    }
  } catch (e) {
    if (e?.name !== 'AbortError' && !layoutDisposed && startSessionGen === getSessionGeneration()) {
      notificationFailStreak += 1
      console.warn('[admin notification]', e)
    }
  } finally {
    if (notificationAbortController === ac) {
      notificationAbortController = null
    }
    notificationInFlight = false
    if (
      trailingNotificationRefresh &&
      !layoutDisposed &&
      startSessionGen === getSessionGeneration() &&
      startPollGen === pollingGeneration &&
      canPollNotifications()
    ) {
      trailingNotificationRefresh = false
      void refreshNotification()
    }
  }
}

const resetNotificationsForSession = () => {
  stopNotificationPolling()
  notificationInFlight = false
  trailingNotificationRefresh = false
  notificationFailStreak = 0
  notificationSeq += 1
  notification.value = { total: 0, categories: {} }
}

// tab 隐藏时暂停轮询，可见时恢复并按需刷新，避免后台空跑与无效请求
const handleVisibility = () => {
  if (document.hidden) {
    stopNotificationPolling()
  } else {
    void ensureAdminAccess()
    void refreshNotification()
    scheduleNotificationPoll()
  }
}

const refreshPermissions = () => {
  invalidateAdminAccess()
  refreshAdminAccess({ force: true })
}
const onAuthorizationStorage = (event) => {
  if (!event.key || event.key === 'nanshan_admin_token' || event.key === 'nanshan_admin_authz_version') {
    if (!localStorage.getItem('nanshan_admin_token')) {
      clearAdminAccess()
    } else {
      refreshPermissions()
    }
  }
}
watch(adminPermissionContext, (context) => {
  if (context.loadState === PERMISSION_STATES.EXPIRED) {
    router.replace('/login')
  } else if (context.loadState !== PERMISSION_STATES.LOADING && !canAccessAdminPath(route.path, context)) {
    router.replace(firstAccessibleAdminPath(context))
  }
})

const onNotificationRefreshEvent = () => {
  void refreshNotification()
}

onMounted(() => {
  layoutDisposed = false
  if (typeof window !== 'undefined') {
    window.__NANSHAN_APP_SHELL_MOUNTS__ = (window.__NANSHAN_APP_SHELL_MOUNTS__ || 0) + 1
  }
  void refreshNotification()
  scheduleNotificationPoll()
  document.addEventListener('visibilitychange', handleVisibility)
  window.addEventListener('nanshan-admin-permissions-denied', refreshPermissions)
  window.addEventListener('nanshan-admin-notification-refresh', onNotificationRefreshEvent)
  window.addEventListener('nanshan-admin-session-cleared', resetNotificationsForSession)
  window.addEventListener('nanshan-admin-session-changed', resetNotificationsForSession)
  window.addEventListener('storage', onAuthorizationStorage)
  permissionsTimer = setInterval(() => {
    if (!layoutDisposed && typeof document !== 'undefined' && !document.hidden && getToken()) {
      void ensureAdminAccess()
    }
  }, 30000)
})
onUnmounted(() => {
  layoutDisposed = true
  stopNotificationPolling()
  document.removeEventListener('visibilitychange', handleVisibility)
  window.removeEventListener('nanshan-admin-permissions-denied', refreshPermissions)
  window.removeEventListener('nanshan-admin-notification-refresh', onNotificationRefreshEvent)
  window.removeEventListener('nanshan-admin-session-cleared', resetNotificationsForSession)
  window.removeEventListener('nanshan-admin-session-changed', resetNotificationsForSession)
  window.removeEventListener('storage', onAuthorizationStorage)
  clearInterval(permissionsTimer)
  permissionsTimer = null
  if (sidebarSettleTimer) {
    clearTimeout(sidebarSettleTimer)
    sidebarSettleTimer = null
  }
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.sidebarAnimating = '0'
  }
})

let sidebarSettleTimer = null
let sidebarToggleSeq = 0
const mainRef = ref(null)

const finishSidebarSettle = () => {
  if (sidebarSettleTimer) {
    clearTimeout(sidebarSettleTimer)
    sidebarSettleTimer = null
  }
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.sidebarAnimating = '0'
  }
  if (!layoutDisposed && typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('nanshan-sidebar-settled'))
  }
}

const onMainTransitionEnd = (event) => {
  if (event.target !== mainRef.value || event.propertyName !== 'margin-left') return
  finishSidebarSettle()
}

const toggleSidebar = () => {
  const reducedMotion = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
  const seq = ++sidebarToggleSeq
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.sidebarAnimating = reducedMotion ? '0' : '1'
  }
  collapsed.value = !collapsed.value
  if (sidebarSettleTimer) clearTimeout(sidebarSettleTimer)
  if (reducedMotion) {
    finishSidebarSettle()
    return
  }
  sidebarSettleTimer = setTimeout(() => {
    if (seq === sidebarToggleSeq) {
      finishSidebarSettle()
    }
  }, 280)
}
</script>

<template>
  <div class="admin-layout">
    <AdminSidebar
      :collapsed="collapsed"
      :notification="notification"
      @toggle="toggleSidebar"
    />

    <div
      ref="mainRef"
      class="admin-main"
      :class="{ collapsed: collapsed }"
      @transitionend="onMainTransitionEnd"
    >
      <AdminHeader
        :collapsed="collapsed"
        :notification="notification"
        @toggle="toggleSidebar"
      />

      <main class="admin-content">
        <AdminPageHeading v-if="heading" v-bind="heading" />
        <RouterView v-slot="{ Component }">
          <KeepAlive :key="authorizationEpoch" :include="KEEP_ALIVE_NAMES" :max="5">
            <component :is="Component" />
          </KeepAlive>
        </RouterView>
      </main>
      <AdminStepUpDialog />
    </div>
  </div>
</template>

<style scoped>
.admin-layout {
  --sidebar-width: 239px;
  --sidebar-collapsed-width: 78px;
  width: 100%;
  min-height: 100vh;
  background: #f5f7fb;
}

.admin-main {
  min-height: 100vh;
  margin-left: var(--sidebar-width, 239px);
  transition: margin-left 0.2s cubic-bezier(0.22, 1, 0.36, 1);
}

.admin-main.collapsed {
  margin-left: var(--sidebar-collapsed-width, 78px);
}

@media (prefers-reduced-motion: reduce) {
  .admin-main {
    transition: none;
  }
}

.admin-content {
  min-height: calc(100vh - 55px);
  padding: 22px 22px 28px 30px;
  background: radial-gradient(ellipse at 91% 2%, #bed8fb 0%, transparent 55%),
    radial-gradient(ellipse at 66% 92%, #cfe2ff 0%, transparent 64%),
    linear-gradient(135deg, #edf4fe, #e4edfc);
}
</style>
