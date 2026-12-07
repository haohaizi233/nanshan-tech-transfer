<script setup>
import { canAdmin, invalidateAdminAccess, refreshAdminAccess } from "../../../utils/adminAccess"
import { clearQueryCache } from '../../../api/adminQueryCache'
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../../../api/client'
import { requestAdminStepUp } from '../../../utils/adminStepUp'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog } from '../../../utils/appDialog.js'

const { runBatch } = useAbortable()

const roles = ref([])
const permGroups = ref([])
const selectedCode = ref('')
const editPerms = ref([])
const editName = ref('')
const editDesc = ref('')
const saving = ref(false)
const loading = ref(false)

const createVisible = ref(false)
const createForm = reactive({ code: '', name: '', description: '' })

const selectedRole = computed(() => roles.value.find((r) => r.code === selectedCode.value) || null)
const isSuperAdmin = computed(() => selectedCode.value === 'super_admin')

const selectRole = (role) => {
  selectedCode.value = role.code
  editName.value = role.name
  editDesc.value = role.description || ''
  editPerms.value = [...(role.permissions || [])]
}

const loadAll = async () => {
  loading.value = true
  try {
    await runBatch(async (req) => {
      const [r, p] = await Promise.all([
        req('/admin/system/roles'),
        req('/admin/system/permissions')
      ])
      if (r === null || p === null) return
      roles.value = r.list || []
      permGroups.value = p.groups || []
      if (roles.value.length && !selectedCode.value) {
        selectRole(roles.value[0])
      } else if (selectedCode.value) {
        const found = roles.value.find((x) => x.code === selectedCode.value)
        if (found) selectRole(found)
      }
    })
  } finally {
    loading.value = false
  }
}

const togglePerm = (code) => {
  if (isSuperAdmin.value) return
  const idx = editPerms.value.indexOf(code)
  if (idx >= 0) editPerms.value.splice(idx, 1)
  else editPerms.value.push(code)
}

const toggleGroup = (group) => {
  if (isSuperAdmin.value) return
  const codes = group.items.map((i) => i.code)
  const allChecked = codes.every((c) => editPerms.value.includes(c))
  if (allChecked) {
    editPerms.value = editPerms.value.filter((c) => !codes.includes(c))
  } else {
    editPerms.value = Array.from(new Set([...editPerms.value, ...codes]))
  }
}

const saveRole = async () => {
  if (!canAdmin('system.role.update')) return
  if (!selectedRole.value || isSuperAdmin.value) return
  saving.value = true
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: 'admin_role_update',
      targetResource: selectedRole.value.code,
      title: '修改角色权限二次认证',
      description: `正在更新角色「${selectedRole.value.name} (${selectedRole.value.code})」的权限配置。`,
      requestPayload: { name: editName.value, description: editDesc.value, permissions: [...editPerms.value] }
    })
    await api(`/admin/system/roles/${selectedRole.value.code}`, {
      method: 'PATCH',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: { name: editName.value, description: editDesc.value, permissions: editPerms.value }
    })
    clearQueryCache()
    invalidateAdminAccess()
    void refreshAdminAccess({ force: true })
    await alertDialog('角色权限已更新并立即生效')
    await loadAll()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '保存失败')
  } finally {
    saving.value = false
  }
}

const submitCreate = async () => {
  if (!canAdmin('system.role.create')) return
  saving.value = true
  try {
    await api('/admin/system/roles', {
      method: 'POST',
      body: { ...createForm, permissions: [] }
    })
    createVisible.value = false
    selectedCode.value = createForm.code.trim().toLowerCase()
    Object.assign(createForm, { code: '', name: '', description: '' })
    await loadAll()
  } catch (err) {
    await alertDialog(err.message || '创建失败')
  } finally {
    saving.value = false
  }
}

onMounted(loadAll)
</script>

<template>
  <div class="rbac-layout">
    <aside class="role-sidebar">
      <div class="side-head">
        <h3>平台角色</h3>
        <button type="button" class="mini-btn" :disabled="!canAdmin('system.role.create')" title="需要 system.role.create 权限" @click="createVisible = true">+ 新增</button>
      </div>
      <div v-if="loading && !roles.length" class="state">加载中…</div>
      <button
        v-for="r in roles"
        :key="r.code"
        type="button"
        class="role-item"
        :class="{ active: r.code === selectedCode }"
        @click="selectRole(r)"
      >
        <div class="role-title">
          <strong>{{ r.name }}</strong>
          <span class="badge">{{ r.memberCount }} 人</span>
        </div>
        <div class="role-code">{{ r.code }}</div>
      </button>
    </aside>

    <section class="perm-panel">
      <template v-if="selectedRole">
        <div class="panel-head">
          <div>
            <h2>{{ selectedRole.name }}（{{ selectedRole.code }}）</h2>
            <p class="desc">{{ selectedRole.description || '无角色说明' }}</p>
          </div>
          <button
            v-if="!isSuperAdmin"
            type="button"
            class="primary-btn"
            :disabled="saving || !canAdmin('system.role.update')" title="需要 system.role.update 权限"
            @click="saveRole"
          >
            {{ saving ? '保存中…' : '保存权限矩阵' }}
          </button>
          <span v-else class="protected-tip">内置超级管理员受保护</span>
        </div>

        <div v-if="!isSuperAdmin" class="meta-edit">
          <input v-model="editName" placeholder="角色名称" />
          <input v-model="editDesc" placeholder="角色说明" />
        </div>

        <div class="groups-grid">
          <div v-for="g in permGroups" :key="g.module" class="perm-group">
            <label class="group-head">
              <input
                type="checkbox"
                :disabled="isSuperAdmin"
                :checked="isSuperAdmin || g.items.every(i => editPerms.includes(i.code))"
                @change="toggleGroup(g)"
              />
              <strong>{{ g.module }}</strong>
            </label>
            <div class="perm-list">
              <label v-for="item in g.items" :key="item.code" class="perm-item">
                <input
                  type="checkbox"
                  :disabled="isSuperAdmin"
                  :checked="isSuperAdmin || editPerms.includes(item.code)"
                  @change="togglePerm(item.code)"
                />
                <span>{{ item.label }}</span>
                <small>{{ item.code }}</small>
              </label>
            </div>
          </div>
        </div>
      </template>
    </section>

    <BaseModal
      :visible="createVisible"
      title="新增自定义角色"
      size="sm"
      :busy="saving"
      body-class="role-form-body"
      @close="createVisible = false"
    >
      <label>角色编码 *</label>
      <input v-model="createForm.code" placeholder="小写字母/数字/下划线，如 data_analyst" />
      <label>角色名称 *</label>
      <input v-model="createForm.name" placeholder="如 数据分析员" />
      <label>说明</label>
      <input v-model="createForm.description" placeholder="描述职责范围" />
      <template #footer>
        <button type="button" class="default-btn" :disabled="saving" @click="createVisible = false">取消</button>
        <button type="button" class="primary-btn" :disabled="saving || !canAdmin('system.role.create')" title="需要 system.role.create 权限" @click="submitCreate">创建</button>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.rbac-layout { display: grid; grid-template-columns: 280px 1fr; gap: 16px; }
.role-sidebar, .perm-panel { padding: 16px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.side-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.side-head h3 { margin: 0; font-size: 15px; }
.mini-btn { padding: 4px 10px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; color: #1677ff; font-size: 12px; }
.role-item { display: block; width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 8px; border: 1px solid #edf1f5; border-radius: 8px; background: #f8fafc; }
.role-item.active { border-color: #1677ff; background: #eff6ff; }
.role-title { display: flex; justify-content: space-between; font-size: 13.5px; color: #0f172a; }
.badge { color: #64748b; font-size: 12px; }
.role-code { margin-top: 3px; color: #64748b; font-size: 12px; }

.panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.panel-head h2 { margin: 0 0 4px; font-size: 16px; color: #0f172a; }
.desc { margin: 0; color: #64748b; font-size: 13px; }
.primary-btn { padding: 8px 16px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.default-btn { padding: 8px 16px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; color: #475569; font-size: 13px; }
.protected-tip { padding: 4px 10px; border-radius: 6px; background: #fef3c7; color: #b45309; font-size: 12px; font-weight: 600; }

.meta-edit { display: grid; grid-template-columns: 200px 1fr; gap: 10px; margin-bottom: 14px; }
.meta-edit input { padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }

.groups-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.perm-group { padding: 14px; border: 1px solid #e8eef5; border-radius: 8px; background: #f8fafc; }
.group-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; font-size: 14px; color: #0f172a; cursor: pointer; }
.perm-list { display: flex; flex-direction: column; gap: 6px; }
.perm-item { display: flex; align-items: center; gap: 8px; font-size: 13px; color: #334155; cursor: pointer; }
.perm-item small { margin-left: auto; color: #94a3b8; font-size: 11px; }

:deep(.role-form-body label) { display: block; margin: 12px 0 6px; }
:deep(.role-form-body label:first-child) { margin-top: 0; }
.state { color: #94a3b8; text-align: center; padding: 20px; }

@media (max-width: 1100px) {
  .rbac-layout { grid-template-columns: 1fr; }
  .groups-grid { grid-template-columns: 1fr; }
}
</style>
