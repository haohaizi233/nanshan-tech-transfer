<script setup>
import { computed, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { adminPermissionContext } from '../../utils/adminAccess'
import { adminNavigationState, beginNavigation } from '../../utils/adminNavigation'
import { filterMenuByPermissions } from '../../utils/adminPermissions'
import { preloadRouteChunk, scheduleIdlePreloads } from '../../router/routeLoaders'
import AdminMenuIcon from './AdminMenuIcon.vue'

const SVG_MENU_ICONS = new Set(['workbench', 'ai', 'knowledgeGraph', 'content', 'log'])

const MENU_ICONS = {
  overview: 0,
  achievement: 1,
  requirement: 2,
  cooperation: 3,
  capital: 4,
  institution: 5,
  review: 6,
  user: 7,
  ai: 8,
  content: 9,
  system: 10,
  log: 11,
  security: 12,
}

const props = defineProps({
  collapsed: {
    type: Boolean,
    default: false
  },
  notification: { type: Object, default: () => ({ categories: {} }) }
})

const emit = defineEmits(['toggle'])

const route = useRoute()
const router = useRouter()
const menuList = [
  {
    name: '数据概览',
    path: '/admin/overview',
    icon: 'overview'
  },
  {
    name: '成果管理',
    path: '/admin/achievements',
    icon: 'achievement'
  },
  {
    name: '需求管理',
    path: '/admin/requirements',
    icon: 'requirement'
  },
  {
    name: '合作对接管理',
    path: '/admin/cooperation',
    icon: 'cooperation'
  },
  {
    name: '技术经理工作台',
    path: '/admin/transfer-workbench',
    icon: 'workbench'
  },
  {
    name: '资本对接管理',
    path: '/admin/capital',
    icon: 'capital'
  },
  {
    name: '机构管理',
    path: '/admin/institutions',
    icon: 'institution'
  },
  {
    name: '机构认证审核',
    path: '/admin/membership-review',
    icon: 'review'
  },
  {
    name: '用户管理',
    path: '/admin/users',
    icon: 'user'
  },
  {
    name: 'AI 服务管理',
    path: '/admin/ai',
    icon: 'ai'
  },
  {
    name: '科技知识图谱',
    path: '/admin/knowledge-graph',
    icon: 'knowledgeGraph'
  },
  {
    name: '内容生态治理',
    path: '/admin/content',
    icon: 'content'
  },
  {
    name: '系统管理',
    path: '/admin/system',
    icon: 'system'
  },
  {
    name: '操作日志',
    path: '/admin/logs',
    icon: 'log'
  },
  {
    name: '安全中心',
    path: '/admin/security',
    icon: 'security'
  }
]

const visibleMenuList = computed(() => filterMenuByPermissions(menuList, adminPermissionContext.value))

let hoverPreloadTimer = null
const scheduleHoverPreload = (path) => {
  if (hoverPreloadTimer) clearTimeout(hoverPreloadTimer)
  hoverPreloadTimer = setTimeout(() => {
    hoverPreloadTimer = null
    preloadRouteChunk(path)
  }, 80)
}
const cancelHoverPreload = () => {
  if (hoverPreloadTimer) {
    clearTimeout(hoverPreloadTimer)
    hoverPreloadTimer = null
  }
}

watch(
  visibleMenuList,
  (list) => {
    if (list.length) {
      scheduleIdlePreloads(list.map((item) => item.path))
    }
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  cancelHoverPreload()
})

const badgeCounts = computed(() => {
  const categories = props.notification?.categories ?? {}
  const review = props.notification?.reviewBreakdown ?? {}
  return {
    '/admin/achievements': review.achievement ?? 0,
    '/admin/requirements': review.demand ?? 0,
    '/admin/cooperation': categories.cooperation ?? 0,
    '/admin/membership-review': (categories.membership ?? 0) + (categories.organization ?? 0),
  }
})

const MODULE_HOME_GROUPS = new Set(['/admin/ai', '/admin/system'])

const goPage = (path) => {
  const cur = route.path.replace(/\/+$/, '')
  const target = path.replace(/\/+$/, '')
  if (cur === target) return
  if (MODULE_HOME_GROUPS.has(target) && cur.startsWith(`${target}/`)) return
  beginNavigation(path, { source: 'sidebar' })
  router.push(path).catch(() => {
    // 重复或被取消的导航由 router.afterEach/onError 统一处理
  })
}

const isActive = (path) => {
  const cur = route.path.replace(/\/+$/, '')
  const target = path.replace(/\/+$/, '')
  return cur === target || cur.startsWith(`${target}/`)
}

const isPending = (path) => {
  const nav = adminNavigationState.value
  if (nav.navigationStatus !== 'pending' || !nav.pendingRoute) return false
  const pending = nav.pendingRoute.replace(/\/+$/, '')
  const target = path.replace(/\/+$/, '')
  return pending === target || pending.startsWith(`${target}/`)
}
</script>

<template>
  <aside
    class="sidebar"
    :class="{ collapsed }"
  >
    <div class="brand">
      <div class="brand-logo">
        <div class="logo-piece logo-piece-left"></div>
        <div class="logo-piece logo-piece-right"></div>
      </div>

      <div
        v-if="!collapsed"
        class="brand-text"
      >
        <div class="brand-title">
          南山科转通
        </div>

        <div class="brand-subtitle">
          后台管理系统
        </div>
      </div>
    </div>

    <nav class="menu">
      <button
        v-for="item in visibleMenuList"
        :key="item.path"
        type="button"
        class="menu-item"
        :class="{ active: isActive(item.path), pending: isPending(item.path) && !isActive(item.path) }"
        :title="collapsed ? item.name : ''"
        @mouseenter="scheduleHoverPreload(item.path)"
        @mouseleave="cancelHoverPreload"
        @focus="preloadRouteChunk(item.path)"
        @click="goPage(item.path)"
      >
        <span
          v-if="SVG_MENU_ICONS.has(item.icon)"
          class="menu-icon menu-icon-svg"
          aria-hidden="true"
        >
          <AdminMenuIcon :name="item.icon" :size="20" />
        </span>
        <span
          v-else
          class="menu-icon"
          :style="{ '--menu-art-index': MENU_ICONS[item.icon] }"
          aria-hidden="true"
        ></span>

        <span
          v-if="!collapsed"
          class="menu-text"
        >
          {{ item.name }}
        </span>
        <span v-if="!collapsed && badgeCounts[item.path] > 0" class="menu-badge">
          {{ badgeCounts[item.path] }}
        </span>
      </button>
    </nav>

    <button
      type="button"
      class="collapse-button"
      @click="emit('toggle')"
    >
      <span class="collapse-icon">
        {{ collapsed ? '»' : '«' }}
      </span>

      <span v-if="!collapsed">
        收起菜单
      </span>
    </button>
  </aside>
</template>

<style scoped>
.sidebar {
  position: fixed;
  z-index: 100;
  left: 0;
  top: 0;
  bottom: 0;

  display: flex;
  flex-direction: column;

  width: var(--sidebar-width, 239px);

  padding: 20px 10px 18px;

  background:
    linear-gradient(
      180deg,
      #062f60 0%,
      #052550 100%
    );

  color: #ffffff;

  transition: width 0.2s cubic-bezier(0.22, 1, 0.36, 1);

  box-shadow:
    2px 0 8px rgba(0, 20, 50, 0.08);
}

.sidebar.collapsed {
  width: var(--sidebar-collapsed-width, 78px);
}

.brand {
  display: flex;
  align-items: center;

  height: 72px;

  padding: 0 11px 15px;
}

.brand-logo {
  position: relative;

  flex-shrink: 0;

  width: 48px;
  height: 48px;

  margin-right: 12px;
}

.logo-piece {
  position: absolute;
}

.logo-piece-left {
  left: 2px;
  top: 1px;

  width: 28px;
  height: 46px;

  clip-path:
    polygon(
      50% 0,
      100% 58%,
      55% 100%,
      0 58%
    );

  background:
    linear-gradient(
      155deg,
      #32c3ff,
      #0872f9
    );
}

.logo-piece-right {
  right: 0;
  bottom: 2px;

  width: 31px;
  height: 33px;

  clip-path:
    polygon(
      0 0,
      100% 100%,
      19% 100%
    );

  background:
    linear-gradient(
      140deg,
      #2c88ff,
      #0754d7
    );
}

.brand-text {
  white-space: nowrap;
}

.brand-title {
  font-size: 20px;
  font-weight: 700;
}

.brand-subtitle {
  margin-top: 4px;
  font-size: 15px;
}

.menu {
  flex: 1;
  margin-top: 8px;
}

.menu-item {
  display: flex;
  align-items: center;

  width: 100%;
  height: 52px;

  margin: 6px 0;
  padding: 0 16px;

  border: 0;
  border-radius: 7px;

  background: transparent;

  color: #e8f1fb;

  font-size: 16px;
  text-align: left;

  transition:
    background 0.2s,
    transform 0.2s;
}

.menu-item:hover {
  background:
    rgba(255, 255, 255, 0.08);
}

.menu-item.active {
  background:
    linear-gradient(
      180deg,
      #1a7fff,
      #0d6cea
    );

  box-shadow:
    0 6px 16px rgba(0, 107, 255, 0.26);
}

.menu-icon {
  display: flex;
  align-items: center;
  justify-content: center;

  flex-shrink: 0;

  width: 24px;
  height: 24px;
}

.menu-text {
  margin-left: 14px;
  white-space: nowrap;
}

.menu-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;

  min-width: 18px;
  height: 18px;
  margin-left: auto;
  padding: 0 5px;

  border: 2px solid rgba(255, 255, 255, 0.9);
  border-radius: 999px;

  background: #ff4d5e;
  color: #ffffff;

  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.sidebar.collapsed .menu-item {
  justify-content: center;
  padding: 0;
}

.collapse-button {
  display: flex;
  align-items: center;

  height: 58px;

  padding: 18px 10px 0;

  border: 0;
  border-top:
    1px solid rgba(255, 255, 255, 0.18);

  background: transparent;

  color: #d8e6f5;

  font-size: 15px;
}

.sidebar.collapsed .collapse-button {
  justify-content: center;
}

.collapse-icon {
  margin-right: 13px;
  font-size: 22px;
}

.sidebar.collapsed .collapse-icon {
  margin-right: 0;
}

:global(.admin-layout .sidebar) {
  padding: 0 13px 11px 16px;
  background: url('../../assets/integrations/sidebar-waves.png') center bottom 55px / 240px 78px no-repeat,
    radial-gradient(ellipse at 13% 3%, #173b68, transparent 44%),
    linear-gradient(155deg, #092951, #061f47 78%, #072857);
}

:global(.admin-layout .sidebar:not(.collapsed)) {
  width: var(--sidebar-width, 239px);
}

@media (prefers-reduced-motion: reduce) {
  .sidebar {
    transition: none;
  }
}

:global(.admin-layout .brand) {
  position: relative;
  flex: 0 0 104px;
  align-items: flex-start;
  padding: 17px 0 0 13px;
}

:global(.admin-layout .brand::after) {
  position: absolute;
  right: -13px;
  bottom: -6px;
  left: -16px;
  height: 43px;
  background: url('../../assets/integrations/sidebar-waves.png') center / 240px 53px no-repeat;
  opacity: .28;
  content: '';
  pointer-events: none;
}

:global(.admin-layout .brand-logo) {
  width: 48px;
  height: 45px;
  background: url('../../assets/integrations/sidebar-brand.png') center / contain no-repeat;
}

:global(.admin-layout .logo-piece) {
  display: none;
}

:global(.admin-layout .brand-subtitle) {
  margin-top: 2px;
  color: #d4e1f7;
  letter-spacing: .5px;
}

:global(.admin-layout .sidebar.collapsed .brand) {
  justify-content: center;
  padding-inline: 0;
}

:global(.admin-layout .sidebar.collapsed .brand-logo) {
  margin-right: 0;
}

:global(.admin-layout .menu) {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  margin: 12px -7px 0;
  padding: 0 7px 8px;
  scrollbar-width: thin;
}

:global(.admin-layout .menu-item) {
  height: 48px;
  margin: 0 0 3.3px;
  padding-inline: 21px 11px;
  border-radius: 11px;
  color: #f6f9ff;
}

:global(.admin-layout .sidebar.collapsed .menu-item) {
  padding-inline: 0;
}

:global(.admin-layout .menu-item.active) {
  background: linear-gradient(135deg, #1a9bff, #0353ee);
  box-shadow: 0 5px 14px #006bff40;
  font-weight: 700;
}

:global(.admin-layout .menu-item.pending) {
  background: rgba(26, 155, 255, 0.22);
}

:global(.admin-layout .menu-icon) {
  background: url('../../assets/integrations/sidebar-icons.png') calc(var(--menu-art-index) * -24px) 0 / 312px 24px no-repeat;
}

:global(.admin-layout .menu-icon.menu-icon-svg) {
  background: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  color: #f6f9ff;
}

:global(.admin-layout .menu-text) {
  margin-left: 16px;
}

:global(.admin-layout .collapse-button) {
  flex: 0 0 52px;
  border-top: 0;
  padding: 0 0 0 22px;
}

:global(.admin-layout .sidebar.collapsed .collapse-button) {
  padding-inline: 0;
}
</style>
