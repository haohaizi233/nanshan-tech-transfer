<script setup>
/**
 * P10-R2：AI 服务管理统一容器。
 * 职责：统一头部（标题/说明/配置状态/待发布变更/发布入口）+ 四个子模块 Tab + 共享配置状态。
 * 业务数据通过 provide 下发给子视图，避免每个 Tab 重复请求 config。
 */
import { computed, provide, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { canAdmin } from '../../../utils/adminAccess'
import { useAbortable } from '../../../api/useAbortable'
import { useAiRuntimeConfig } from '../../../composables/ai-runtime/useAiRuntimeConfig'
import { useAiRuntimePublish } from '../../../composables/ai-runtime/useAiRuntimePublish'
import { useAiActionState } from '../../../composables/ai-runtime/useAiActionState'
import '../../../styles/ai-management.css'

const route = useRoute()
const requests = useAbortable({ abortOnDeactivate: true })
const actions = useAiActionState()
const config = useAiRuntimeConfig({ requests })
const publish = useAiRuntimePublish({ config, actions, requests })

const canPublish = computed(() => canAdmin('ai.runtime.publish'))
const canRead = computed(() => canAdmin('ai.model.read'))
const canCredential = computed(() => canAdmin('ai.credential.manage'))
const canRoute = computed(() => canAdmin('ai.routing.manage'))
const canHealth = computed(() => canAdmin('ai.model.monitor') || canAdmin('ai.health.read'))

const tabs = computed(() => [
  { key: 'models', label: '模型管理', to: '/admin/ai/manage/models', permission: true },
  { key: 'providers', label: '服务与密钥', to: '/admin/ai/manage/providers', permission: canCredential.value },
  { key: 'policies', label: '业务策略', to: '/admin/ai/manage/policies', permission: canRoute.value },
  { key: 'releases', label: '发布记录', to: '/admin/ai/manage/releases', permission: canRead.value },
].filter((tab) => tab.permission))

const currentTab = computed(() => route.name === 'ai-manage-providers' ? 'providers'
  : route.name === 'ai-manage-policies' ? 'policies'
    : route.name === 'ai-manage-releases' ? 'releases' : 'models')

const pendingCount = computed(() => config.pendingChangeCount.value || 0)
const loaded = ref(false)
const loadError = ref('')

onMounted(async () => {
  try {
    const data = await config.refresh()
    loaded.value = Boolean(data)
  } catch (error) {
    loadError.value = error?.message || '配置读取失败'
  }
})

// 子视图共享：只读 config + 发布动作；不重复拉取基础配置。
provide('aiManagement', {
  config, publish, actions, requests,
  canPublish, canRead, canCredential, canRoute, canHealth,
  refresh: () => config.refresh(),
})
</script>

<template>
  <div class="ai-management">
    <header class="ai-management__header">
      <div>
        <h1 class="ai-management__title">AI 服务管理</h1>
        <p class="ai-management__desc">统一管理 AI 模型、服务连接与业务调用策略。</p>
      </div>
      <div class="ai-management__summary">
        <span class="ai-management__summary-label">当前配置</span>
        <span class="ai-management__summary-value">{{ config.activeVersion.value ?? '尚未发布' }}</span>
        <span class="ai-management__summary-label">待发布变更</span>
        <span class="ai-management__summary-value" :style="{ color: pendingCount ? 'var(--aim-warning)' : 'var(--aim-muted)' }">
          {{ pendingCount ? `${pendingCount} 项` : '无' }}
        </span>
        <RouterLink
          v-if="canPublish && pendingCount"
          class="aim-btn aim-btn--primary aim-btn--sm"
          :to="{ name: 'ai-manage-releases' }"
        >查看变更并发布</RouterLink>
      </div>
    </header>

    <nav class="ai-management__tabs" aria-label="AI 服务管理子导航">
      <RouterLink
        v-for="tab in tabs" :key="tab.key" :to="tab.to"
        class="ai-management__tab" :class="{ 'is-current': currentTab === tab.key }"
        :aria-current="currentTab === tab.key ? 'page' : undefined"
      >{{ tab.label }}</RouterLink>
    </nav>

    <div v-if="loadError" class="ai-feedback ai-feedback--error" role="alert">
      {{ loadError }} <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="config.refresh()">重试</button>
    </div>
    <!-- 页面级操作反馈：成功/失败非阻塞展示，不推动页面布局 -->
    <div v-if="actions.error.value" class="ai-feedback ai-feedback--error" role="alert">
      {{ actions.error.value }}
      <button class="aim-btn aim-btn--secondary aim-btn--sm" @click="actions.clear()">关闭</button>
    </div>
    <div v-else-if="actions.message.value" class="ai-feedback ai-feedback--info" role="status">
      {{ actions.message.value }}
      <button class="aim-btn aim-btn--ghost aim-btn--sm" @click="actions.clear()">关闭</button>
    </div>
    <div v-if="!loaded && !loadError" class="ai-card" role="status" aria-label="正在加载配置">
      <div class="ai-skeleton" style="height: 24px; width: 30%; margin-bottom: 12px" />
      <div class="ai-skeleton" style="height: 16px; width: 60%; margin-bottom: 8px" />
      <div class="ai-skeleton" style="height: 40px; width: 100%" />
    </div>

    <main v-else class="ai-management__body">
      <RouterView v-slot="{ Component }">
        <component :is="Component" :key="route.name" />
      </RouterView>
    </main>
  </div>
</template>
