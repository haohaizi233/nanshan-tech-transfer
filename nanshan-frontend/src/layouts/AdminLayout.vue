<script setup>
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/client'
import { adminPermissionContext, invalidateAdminAccess, refreshAdminAccess } from '../utils/adminAccess'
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
const notification = ref({ total: 0, categories: {} })
let notificationTimer = null
let permissionsTimer = null
let notificationInFlight = false
const refreshNotification = async () => {
  if (notificationInFlight) return
  notificationInFlight = true
  try { notification.value = await api('/admin/notifications/summary') } catch (e) { console.warn('[admin notification]', e) }
  finally { notificationInFlight = false }
}

// tab 隐藏时暂停轮询，可见时恢复并立即刷新一次，避免后台空跑与无效请求
const handleVisibility = () => {
  if (document.hidden) {
    if (notificationTimer) { clearInterval(notificationTimer); notificationTimer = null }
  } else {
    refreshAdminAccess()
    if (!notificationTimer) { refreshNotification(); notificationTimer = setInterval(refreshNotification, 5000) }
  }
}

const refreshPermissions = () => {
  invalidateAdminAccess()
  refreshAdminAccess()
}
const onAuthorizationStorage = (event) => {
  if (!event.key || event.key === 'nanshan_admin_token' || event.key === 'nanshan_admin_authz_version') {
    refreshPermissions()
  }
}
watch(adminPermissionContext, (context) => {
  if (context.loadState === PERMISSION_STATES.EXPIRED) {
    router.replace('/login')
  } else if (context.loadState !== PERMISSION_STATES.LOADING && !canAccessAdminPath(route.path, context)) {
    router.replace(firstAccessibleAdminPath(context))
  }
})

onMounted(() => {
  refreshNotification()
  notificationTimer = setInterval(refreshNotification, 5000)
  document.addEventListener('visibilitychange', handleVisibility)
  window.addEventListener('nanshan-admin-permissions-denied', refreshPermissions)
  window.addEventListener('storage', onAuthorizationStorage)
  permissionsTimer = setInterval(() => { if (!document.hidden) refreshAdminAccess() }, 30000)
})
onUnmounted(() => {
  clearInterval(notificationTimer); notificationTimer = null
  document.removeEventListener('visibilitychange', handleVisibility)
  window.removeEventListener('nanshan-admin-permissions-denied', refreshPermissions)
  window.removeEventListener('storage', onAuthorizationStorage)
  clearInterval(permissionsTimer)
})

const toggleSidebar = () => {
  collapsed.value = !collapsed.value
}
</script>

<template>
  <div class="admin-layout" :class="{ 'integrations-layout': route.name === 'system-integrations' }">
    <AdminSidebar
      :collapsed="collapsed"
      :notification="notification"
      @toggle="toggleSidebar"
    />

    <div
      class="admin-main"
      :class="{ collapsed: collapsed }"
    >
      <AdminHeader
        :collapsed="collapsed"
        :notification="notification"
        @toggle="toggleSidebar"
      />

      <main class="admin-content">
        <AdminPageHeading v-if="heading" v-bind="heading" />
        <RouterView />
      </main>
      <AdminStepUpDialog />
    </div>
  </div>
</template>

<style scoped>
.admin-layout {
  width: 100%;
  min-height: 100vh;
  background: #f5f7fb;
}

.admin-main {
  min-height: 100vh;
  margin-left: 239px;
  transition: margin-left 0.25s ease;
}

.admin-main.collapsed {
  margin-left: 78px;
}

.admin-content {
  min-height: calc(100vh - 55px);
  padding: 22px 22px 28px 30px;
  background: radial-gradient(ellipse at 91% 2%, #bed8fb 0%, transparent 55%),
    radial-gradient(ellipse at 66% 92%, #cfe2ff 0%, transparent 64%),
    linear-gradient(135deg, #edf4fe, #e4edfc);
}

.integrations-layout .admin-content {
  padding: 0;
}

:global(html:has(.admin-layout)) {
  scrollbar-gutter: auto;
}
</style>
