<script setup>
import { computed } from 'vue'
import { adminPermissionContext } from '../../utils/adminAccess'
import { canAccessAdminPath } from '../../utils/adminPermissions'

const props = defineProps({
  label: { type: String, required: true },
  tabs: { type: Array, required: true },
})
const visibleTabs = computed(() => props.tabs.filter(tab => canAccessAdminPath(tab.to, adminPermissionContext.value)))
</script>

<template>
  <nav class="admin-module-tabs" :aria-label="label">
    <RouterLink v-for="tab in visibleTabs" :key="tab.key" :to="tab.to" exact-active-class="is-current">
      {{ tab.label }}
    </RouterLink>
  </nav>
</template>

<style scoped>
.admin-module-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 16px;
  padding: 7px;
  border: 1px solid var(--admin-border);
  border-radius: 14px;
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow);
}

.admin-module-tabs a {
  padding: 8px 16px;
  border-radius: 8px;
  color: var(--admin-muted);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
}

.admin-module-tabs a:hover {
  background: #e8f2ff;
  color: #105bc1;
}

.admin-module-tabs a.is-current {
  background: var(--admin-primary);
  color: white;
  box-shadow: 0 4px 9px #1868e739;
}
</style>
