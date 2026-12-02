<script setup>
import AdminPageHeading from '../../components/layout/AdminPageHeading.vue'
import AdminModuleTabs from '../../components/layout/AdminModuleTabs.vue'

const tabs = [
  { key: 'overview', label: '推荐概览', to: '/admin/ai/overview' },
  { key: 'records', label: '推荐记录', to: '/admin/ai/records' },
  { key: 'strategy', label: '推荐策略', to: '/admin/ai/strategy' },
  { key: 'lab', label: '推荐实验室', to: '/admin/ai/lab' },
  { key: 'feedback', label: '反馈与纠错', to: '/admin/ai/feedback' },
  { key: 'runtime', label: '运行监控', to: '/admin/ai/runtime' }
]
</script>

<template>
  <div class="module-shell">
    <AdminPageHeading title="AI 推荐管理" description="管理科技成果匹配、推荐策略和运营反馈" :icon="8" />
    <AdminModuleTabs label="AI 推荐管理子导航" :tabs="tabs" />

    <RouterView />
  </div>
</template>
