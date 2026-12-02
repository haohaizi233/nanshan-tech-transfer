<script setup>
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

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
    <header class="module-header">
      <div>
        <h1>AI 推荐管理</h1>
        <p class="subtitle">科技成果智能匹配、算法效果及推荐运营中心</p>
      </div>
    </header>

    <nav class="tab-bar" aria-label="AI 推荐管理子导航">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        class="tab-btn"
        :class="{ active: route.path === tab.to }"
        @click="router.push(tab.to)"
      >
        {{ tab.label }}
      </button>
    </nav>

    <RouterView />
  </div>
</template>

<style scoped>
.module-shell {
  width: 100%;
}

.module-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin-bottom: 16px;
}

.module-header h1 {
  margin: 0 0 4px;
  color: #1f2937;
  font-size: 20px;
  font-weight: 700;
}

.subtitle {
  margin: 0;
  color: #64748b;
  font-size: 13px;
}

.tab-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
  padding: 6px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.tab-btn {
  padding: 8px 16px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: #475569;
  font-size: 13.5px;
  font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.tab-btn:hover {
  background: #f1f5f9;
  color: #1e293b;
}

.tab-btn.active {
  background: #1677ff;
  color: #ffffff;
  font-weight: 600;
}
</style>
