<script setup>
import AdminPageHeading from '../../components/layout/AdminPageHeading.vue'
import AdminModuleTabs from '../../components/layout/AdminModuleTabs.vue'

const tabs = [
  { key: 'overview', label: '推荐概览', to: '/admin/ai/overview' },
  { key: 'records', label: '推荐记录', to: '/admin/ai/records' },
  { key: 'strategy', label: '推荐策略', to: '/admin/ai/strategy' },
  { key: 'lab', label: '推荐实验室', to: '/admin/ai/lab' },
  { key: 'feedback', label: '反馈与纠错', to: '/admin/ai/feedback' },
  { key: 'models', label: '模型管理', to: '/admin/ai/manage/models' },
  { key: 'service-policy', label: '服务策略', to: '/admin/ai/manage/policies' },
  { key: 'runtime', label: '运行监控', to: '/admin/ai/runtime' }
]
</script>

<template>
  <div class="module-shell">
    <AdminPageHeading title="AI 服务管理" description="管理模型服务、业务分配与推荐运营" :icon="8" />
    <AdminModuleTabs label="AI 服务管理子导航" :tabs="tabs" />

    <RouterView v-slot="{ Component, route }">
      <component :is="Component" :key="route.name" />
    </RouterView>
  </div>
</template>
