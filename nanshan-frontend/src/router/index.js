/* global __APP_BUILD_ID__ */
import {
  NavigationFailureType,
  createRouter,
  createWebHistory,
  isNavigationFailure,
} from 'vue-router'

import { getToken } from '../api/client'
import { ensureAdminAccess } from '../utils/adminAccess'
import {
  adoptOrBeginNavigation,
  cancelNavigation,
  commitNavigation,
  failNavigation,
  updateNavigationTarget,
} from '../utils/adminNavigation'
import { showToast } from '../utils/toast'
import { PERMISSION_STATES, canAccessAdminPath, firstAccessibleAdminPath, firstAccessibleChild } from '../utils/adminPermissions'
import LoginView from '../views/auth/LoginView.vue'
import RegisterView from '../views/auth/RegisterView.vue'

import AdminLayout from '../layouts/AdminLayout.vue'

// 管理页懒加载：减小首屏 bundle，按需加载各功能模块
const OverviewView = () => import('../views/admin/OverviewView.vue')
const AchievementView = () => import('../views/admin/AchievementView.vue')
const AchievementImportView = () => import('../views/admin/AchievementImportView.vue')
const InstitutionView = () => import('../views/admin/InstitutionView.vue')
const MembershipReviewView = () => import('../views/admin/MembershipReviewView.vue')
const UserView = () => import('../views/admin/UserView.vue')
const ContentView = () => import('../views/admin/ContentView.vue')
const AiConfigView = () => import('../views/admin/AiConfigView.vue')
const SystemView = () => import('../views/admin/SystemView.vue')
const LogView = () => import('../views/admin/LogView.vue')
const RequirementView = () => import('../views/admin/RequirementView.vue')

const RequirementDetailView = () => import('../views/admin/RequirementDetailView.vue')

const CooperationView = () => import('../views/admin/CooperationView.vue')

const CooperationDetailView = () => import('../views/admin/CooperationDetailView.vue')
const CapitalView = () => import('../views/admin/CapitalView.vue')

const routes = [
  {
    path: '/',
    redirect: '/login'
  },

  {
    path: '/login',
    name: 'login',
    component: LoginView
  },

  {
    path: '/register',
    name: 'register',
    component: RegisterView
  },
  {
    path: '/forgot-password',
    name: 'forgot-password',
    component: () => import('../views/auth/ForgotPasswordView.vue')
  },
  {
    path: '/reset-password',
    name: 'reset-password',
    component: () => import('../views/auth/ResetPasswordView.vue')
  },

  {
    path: '/admin',
    component: AdminLayout,

    children: [
      {
        path: 'overview',
        name: 'overview',
        component: OverviewView,

        meta: {
          parent: '首页',
          title: '数据概览'
        }
      },

      {
        path: 'achievements',
        name: 'achievements',
        component: AchievementView,

        meta: {
          parent: '成果管理',
          title: '成果列表'
        }
      },

      {
        path: 'achievement-imports',
        name: 'achievement-imports',
        component: AchievementImportView,
        meta: {
          parent: '成果管理',
          title: '成果导入暂存'
        }
      },

      {
        path: 'requirements',
        name: 'requirements',
        component: RequirementView,

        meta: {
          parent: '需求管理',
          title: '需求列表'
        }
      },

      {
        path: 'requirements/:id',
        name: 'requirement-detail',
        component: RequirementDetailView,

        meta: {
          parent: '需求管理',
          title: '需求详情'
        }
      },

      {
        path: 'cooperation',

        name: 'cooperation',

        component:
          CooperationView,

        meta: {
          parent:
            '合作对接管理',

          title:
            '对接列表'
        }
      },

      {
        path:
          'cooperation/:id',

        name:
          'cooperation-detail',

        component:
          CooperationDetailView,

        meta: {
          parent:
            '合作对接管理',

          title:
            '对接详情'
        }
      },

      {
        path: 'capital',
        name: 'capital',
        component: CapitalView,
        meta: {
          parent: '资本对接管理',
          title: '资源列表'
        }
      },

      {
        path: 'institutions',
        name: 'institutions',
        component: InstitutionView,

        meta: {
          parent: '机构管理',
          title: '机构列表'
        }
      },

      {
        path: 'membership-review',
        name: 'membership-review',
        component: MembershipReviewView,

        meta: {
          parent: '机构管理',
          title: '机构认证审核'
        }
      },

      {
        path: 'users',
        name: 'users',
        component: UserView,

        meta: {
          parent: '用户管理',
          title: '用户列表'
        }
      },

      {
        path: 'ai',
        component: AiConfigView,
        meta: { parent: 'AI 服务管理', title: 'AI 推荐运营' },
        children: [
          {
            path: 'overview',
            name: 'ai-overview',
            component: () => import('../views/admin/ai/RecommendationOverview.vue'),
            meta: { parent: 'AI 服务管理', title: '推荐概览' }
          },
          {
            path: 'records',
            name: 'ai-records',
            component: () => import('../views/admin/ai/RecommendationRecords.vue'),
            meta: { parent: 'AI 服务管理', title: '推荐记录' }
          },
          {
            path: 'strategy',
            name: 'ai-strategy',
            component: () => import('../views/admin/ai/RecommendationStrategy.vue'),
            meta: { parent: 'AI 服务管理', title: '推荐策略' }
          },
          {
            path: 'lab',
            name: 'ai-lab',
            component: () => import('../views/admin/ai/RecommendationLab.vue'),
            meta: { parent: 'AI 服务管理', title: '推荐实验室' }
          },
          {
            path: 'feedback',
            name: 'ai-feedback',
            component: () => import('../views/admin/ai/RecommendationFeedback.vue'),
            meta: { parent: 'AI 服务管理', title: '反馈与纠错' }
          },
          {
            path: 'models',
            name: 'ai-models',
            redirect: { name: 'ai-manage-models' },
            meta: { parent: 'AI 服务管理', title: '模型管理' }
          },
          {
            path: 'service-policy',
            name: 'ai-service-policy',
            redirect: { name: 'ai-manage-policies' },
            meta: { parent: 'AI 服务管理', title: '服务策略' }
          },
          {
            path: 'runtime',
            name: 'ai-runtime',
            component: () => import('../views/admin/ai/AiRuntimeMonitor.vue'),
            meta: { parent: 'AI 服务管理', title: '运行监控' }
          },
          {
            path: 'manage',
            component: () => import('../views/admin/ai/AiManagementLayout.vue'),
            meta: { parent: 'AI 服务管理', title: 'AI 服务管理' },
            children: [
              {
                path: 'models',
                name: 'ai-manage-models',
                component: () => import('../views/admin/ai/AiModelsView.vue'),
                meta: { parent: 'AI 服务管理', title: '模型管理' }
              },
              {
                path: 'providers',
                name: 'ai-manage-providers',
                component: () => import('../views/admin/ai/AiProvidersView.vue'),
                meta: { parent: 'AI 服务管理', title: '服务与密钥' }
              },
              {
                path: 'policies',
                name: 'ai-manage-policies',
                component: () => import('../views/admin/ai/AiPoliciesView.vue'),
                meta: { parent: 'AI 服务管理', title: '业务策略' }
              },
              {
                path: 'releases',
                name: 'ai-manage-releases',
                component: () => import('../views/admin/ai/AiReleasesView.vue'),
                meta: { parent: 'AI 服务管理', title: '发布记录' }
              }
            ]
          }
        ]
      },

      {
        path: 'content',
        name: 'content',
        component: ContentView,
        meta: { parent: '内容管理', title: '内容生态治理' }
      },

      {
        path: 'system',
        component: SystemView,
        meta: { parent: '系统管理', title: '系统管理中心' },
        children: [
          {
            path: 'overview',
            name: 'system-overview',
            component: () => import('../views/admin/system/SystemOverview.vue'),
            meta: { parent: '系统管理', title: '系统概况' }
          },
          {
            path: 'administrators',
            name: 'system-administrators',
            component: () => import('../views/admin/system/AdministratorManagement.vue'),
            meta: { parent: '系统管理', title: '管理员管理' }
          },
          {
            path: 'roles',
            name: 'system-roles',
            component: () => import('../views/admin/system/RolePermissionManagement.vue'),
            meta: { parent: '系统管理', title: '角色权限' }
          },
          {
            path: 'config',
            name: 'system-config',
            component: () => import('../views/admin/system/PlatformConfiguration.vue'),
            meta: { parent: '系统管理', title: '平台配置' }
          },
          {
            path: 'integrations',
            name: 'system-integrations',
            component: () => import('../views/admin/system/IntegrationManagement.vue'),
            meta: { parent: '系统管理', title: '第三方服务' }
          },
          {
            path: 'maintenance',
            name: 'system-maintenance',
            component: () => import('../views/admin/system/MaintenanceVersion.vue'),
            meta: { parent: '系统管理', title: '维护与版本' }
          }
        ]
      },

      {
        path: 'logs',
        name: 'logs',
        component: LogView,
        meta: { parent: '系统管理', title: '操作日志' }
      },
      {
        path: 'security',
        name: 'security',
        component: () => import('../views/admin/AccountSecurityView.vue'),
        meta: { parent: '系统管理', title: '账号安全' }
      },
      {
        path: 'knowledge-graph',
        name: 'knowledge-graph',
        component: () => import('../views/admin/KnowledgeGraphView.vue'),
        meta: { parent: '系统管理', title: '科技知识图谱' }
      },
      {
        path: 'transfer-workbench',
        name: 'transfer-workbench',
        component: () => import('../views/admin/TransferWorkbenchView.vue'),
        meta: { parent: '合作对接管理', title: '技术经理工作台' }
      }
    ]
  },

  {
    path: '/admin/:pathMatch(.*)*',
    name: 'admin-not-found',
    redirect: '/admin/security'
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    redirect: () => (getToken() ? '/admin' : '/login')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

const routeNavIds = new WeakMap()
let pendingRedirectNav = null

router.beforeEach(async (to) => {
  const isAdminPath = to.path === '/admin' || to.path.startsWith('/admin/')
  if (!isAdminPath) {
    if (getToken() && ['/login', '/register', '/forgot-password', '/reset-password'].includes(to.path)) {
      return { path: '/admin' }
    }
    return
  }
  if (!getToken()) {
    failNavigation('未登录')
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  let navId
  if (pendingRedirectNav && pendingRedirectNav.path === to.path) {
    navId = pendingRedirectNav.navId
    pendingRedirectNav = null
  } else {
    pendingRedirectNav = null
    navId = adoptOrBeginNavigation(to.path)
  }
  routeNavIds.set(to, navId)

  const context = await ensureAdminAccess()
  if (context.loadState === PERMISSION_STATES.EXPIRED) {
    failNavigation('登录已过期', navId)
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  const normalized = to.path.replace(/\/+$/, '')
  if (normalized === '/admin') {
    const target = firstAccessibleAdminPath(context)
    if (target && target !== normalized) {
      updateNavigationTarget(navId, target)
      pendingRedirectNav = { path: target, navId }
      return { path: target }
    }
    return
  }
  if (normalized === '/admin/ai' || normalized === '/admin/system') {
    const target = firstAccessibleChild(normalized, context) || firstAccessibleAdminPath(context)
    if (target && target !== normalized) {
      updateNavigationTarget(navId, target)
      pendingRedirectNav = { path: target, navId }
      return { path: target }
    }
    return
  }
  if (!canAccessAdminPath(to.path, context)) {
    const fallback = firstAccessibleAdminPath(context)
    if (fallback && fallback !== normalized) {
      updateNavigationTarget(navId, fallback)
      pendingRedirectNav = { path: fallback, navId }
      return { path: fallback }
    }
  }
})

router.afterEach((to, _from, failure) => {
  const navId = routeNavIds.get(to)
  if (pendingRedirectNav && pendingRedirectNav.navId === navId) {
    pendingRedirectNav = null
  }
  if (!failure) {
    commitNavigation(to.path, navId)
    return
  }
  if (isNavigationFailure(failure, NavigationFailureType.duplicated)) {
    cancelNavigation(navId, 'duplicated')
    return
  }
  if (
    isNavigationFailure(failure, NavigationFailureType.aborted) ||
    isNavigationFailure(failure, NavigationFailureType.cancelled)
  ) {
    cancelNavigation(navId, 'cancelled')
    return
  }
  failNavigation(String(failure.message || '导航失败'), navId)
})

function extractFailedChunkId(msg) {
  const match = msg.match(/https?:\/\/[^\s'"]+\/assets\/([^/?\s'"]+)/i) || msg.match(/\/assets\/([^/?\s'"]+)/i)
  return match ? match[1] : 'unknown'
}

router.onError((error, to) => {
  const navId = to ? routeNavIds.get(to) : undefined
  if (pendingRedirectNav && pendingRedirectNav.navId === navId) {
    pendingRedirectNav = null
  }
  const msg = String(error?.message || '')
  const isCurrent = navId != null && failNavigation(msg || '页面加载失败', navId)
  if (!isCurrent) {
    // 过期/被取代的导航 chunk 错误严禁触发整页刷新或错误提示
    return
  }
  const isChunkError = /Failed to fetch dynamically imported module|Importing a module script failed|Loading chunk [\w-]+ failed|ChunkLoadError/i.test(msg)
  if (!isChunkError) return
  try {
    const buildId = typeof __APP_BUILD_ID__ !== 'undefined' ? __APP_BUILD_ID__ : 'dev'
    const chunkKey = `nanshan_chunk_reloaded:${buildId}:${extractFailedChunkId(msg)}`
    const versionKey = `nanshan_chunk_reloaded_build:${buildId}`
    if (!sessionStorage.getItem(versionKey) && !sessionStorage.getItem(chunkKey)) {
      sessionStorage.setItem(versionKey, '1')
      sessionStorage.setItem(chunkKey, '1')
      window.location.assign(to?.fullPath || window.location.href)
      return
    }
    showToast('页面资源版本已更新，请刷新浏览器页面重试')
  } catch {
    showToast('页面资源加载失败，请刷新浏览器页面重试')
  }
})

export default router
