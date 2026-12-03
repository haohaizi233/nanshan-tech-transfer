import {
  createRouter,
  createWebHistory
} from 'vue-router'

import { api, getSavedUser, getToken } from '../api/client'
import { PERMISSION_STATES, canAccessAdminPath } from '../utils/adminPermissions'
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

const isOrgAdminOnly = () => {
  const roles = getSavedUser()?.roles || []
  return roles.includes('org_admin') && !roles.includes('admin')
}

const orgAdminAllowedPaths = [
  '/admin/achievements',
  '/admin/requirements',
  '/admin/cooperation',
  '/admin/users',
  '/admin/security'
]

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
        path: '',
        redirect: () => (isOrgAdminOnly() ? '/admin/achievements' : '/admin/overview')
      },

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
        redirect: '/admin/ai/overview',
        meta: { parent: 'AI推荐管理', title: 'AI 推荐运营' },
        children: [
          {
            path: 'overview',
            name: 'ai-overview',
            component: () => import('../views/admin/ai/RecommendationOverview.vue'),
            meta: { parent: 'AI推荐管理', title: '推荐概览' }
          },
          {
            path: 'records',
            name: 'ai-records',
            component: () => import('../views/admin/ai/RecommendationRecords.vue'),
            meta: { parent: 'AI推荐管理', title: '推荐记录' }
          },
          {
            path: 'strategy',
            name: 'ai-strategy',
            component: () => import('../views/admin/ai/RecommendationStrategy.vue'),
            meta: { parent: 'AI推荐管理', title: '推荐策略' }
          },
          {
            path: 'lab',
            name: 'ai-lab',
            component: () => import('../views/admin/ai/RecommendationLab.vue'),
            meta: { parent: 'AI推荐管理', title: '推荐实验室' }
          },
          {
            path: 'feedback',
            name: 'ai-feedback',
            component: () => import('../views/admin/ai/RecommendationFeedback.vue'),
            meta: { parent: 'AI推荐管理', title: '反馈与纠错' }
          },
          {
            path: 'runtime',
            name: 'ai-runtime',
            component: () => import('../views/admin/ai/AiRuntimeMonitor.vue'),
            meta: { parent: 'AI推荐管理', title: '运行监控' }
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
        redirect: '/admin/system/overview',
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
      }
    ]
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

let cachedPermCtx = null
let cachedPermToken = ''

if (typeof window !== 'undefined') {
  window.addEventListener('storage', (e) => {
    if (e.key === 'nanshan_admin_authz_version' || e.key === 'nanshan_admin_token') {
      cachedPermCtx = null
      cachedPermToken = ''
    }
  })
}

export function invalidateRouterPermCache() {
  cachedPermCtx = null
  cachedPermToken = ''
}

async function resolveRouterPermCtx() {
  const token = getToken()
  if (!token) {
    cachedPermCtx = null
    cachedPermToken = ''
    return { loadState: PERMISSION_STATES.EXPIRED, permissions: [] }
  }
  if (cachedPermToken === token && cachedPermCtx && cachedPermCtx.loadState === PERMISSION_STATES.READY) {
    return cachedPermCtx
  }
  try {
    const data = await api('/admin/me/permissions', { skipErrorToast: true })
    cachedPermCtx = { ...data, loadState: PERMISSION_STATES.READY }
    cachedPermToken = token
    if (typeof localStorage !== 'undefined' && data?.authorizationVersion != null) {
      localStorage.setItem('nanshan_admin_authz_version', String(data.authorizationVersion))
    }
    return cachedPermCtx
  } catch (err) {
    if (err?.status === 401) {
      return { loadState: PERMISSION_STATES.EXPIRED, permissions: [] }
    }
    return { loadState: PERMISSION_STATES.FAILED, permissions: [] }
  }
}

router.beforeEach(async to => {
  if (to.path.startsWith('/admin') && !getToken()) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.path === '/login' && getToken()) {
    return { path: isOrgAdminOnly() ? '/admin/achievements' : '/admin/overview' }
  }
  // 已认证用户不应停留在注册页
  if (to.path === '/register' && getToken()) {
    return { path: isOrgAdminOnly() ? '/admin/achievements' : '/admin/overview' }
  }
  if ((to.path === '/forgot-password' || to.path === '/reset-password') && getToken()) {
    return { path: isOrgAdminOnly() ? '/admin/achievements' : '/admin/overview' }
  }
  if (
    isOrgAdminOnly() &&
    to.path.startsWith('/admin') &&
    !orgAdminAllowedPaths.some(path => to.path === path || to.path.startsWith(path + '/'))
  ) {
    return { path: '/admin/achievements' }
  }
  if (!isOrgAdminOnly() && to.path.startsWith('/admin')) {
    const ctx = await resolveRouterPermCtx()
    if (ctx?.loadState === PERMISSION_STATES.EXPIRED) {
      return { path: '/login', query: { redirect: to.fullPath } }
    }
    if (!canAccessAdminPath(to.path, ctx) && to.path !== '/admin/security') {
      return { path: '/admin/security' }
    }
  }
})

export default router
