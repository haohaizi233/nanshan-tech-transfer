<script setup>
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const tabs = [
  { key: 'overview', label: '系统概况', to: '/admin/system/overview' },
  { key: 'administrators', label: '管理员管理', to: '/admin/system/administrators' },
  { key: 'roles', label: '角色权限', to: '/admin/system/roles' },
  { key: 'config', label: '平台配置', to: '/admin/system/config' },
  { key: 'integrations', label: '第三方服务', to: '/admin/system/integrations' },
  { key: 'maintenance', label: '维护与版本', to: '/admin/system/maintenance' }
]
</script>

<template>
  <div class="module-shell">
    <header class="module-header">
      <div>
        <h1>系统管理</h1>
        <p class="subtitle">统一管理平台运行状态、后台权限及系统配置</p>
      </div>
    </header>

    <nav class="tab-bar" aria-label="系统管理子导航">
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
