<script setup>
import { useRoute } from 'vue-router'
import AdminPageHeading from '../../components/layout/AdminPageHeading.vue'
import AdminModuleTabs from '../../components/layout/AdminModuleTabs.vue'

const route = useRoute()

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
    <template v-if="route.name !== 'system-integrations'">
      <AdminPageHeading title="系统管理" description="管理平台运行状态、后台权限及系统配置" :icon="10" />
      <AdminModuleTabs label="系统管理子导航" :tabs="tabs" />
    </template>

    <RouterView v-slot="{ Component }">
      <component :is="Component">
        <template v-if="route.name === 'system-integrations'" #module-navigation>
          <AdminModuleTabs label="系统管理子导航" :tabs="tabs" />
        </template>
      </component>
    </RouterView>
  </div>
</template>
