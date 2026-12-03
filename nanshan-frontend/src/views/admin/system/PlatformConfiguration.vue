<script setup>
import { canAdmin } from "../../../utils/adminAccess"
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../../../api/client'
import { requestAdminStepUp } from '../../../utils/adminStepUp'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog, confirmDialog } from '../../../utils/appDialog.js'

const { run: runApi } = useAbortable()

const state = ref(null)
const form = reactive({})
const changeReason = ref('')
const saving = ref(false)
const loading = ref(false)

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const groupedSchema = computed(() => {
  const groups = {}
  for (const item of state.value?.schema || []) {
    if (!groups[item.group]) groups[item.group] = []
    groups[item.group].push(item)
  }
  return groups
})

const loadConfig = async () => {
  loading.value = true
  try {
    const data = await runApi('/admin/system/config')
    if (data !== null) {
      state.value = data
      const src = data.draft?.configData || data.published?.configData || {}
      for (const item of data.schema || []) {
        form[item.key] = src[item.key] ?? item.default
      }
      changeReason.value = data.draft?.changeReason || ''
    }
  } finally {
    loading.value = false
  }
}

const saveDraft = async () => {
  if (!canAdmin('system.config.edit')) return
  saving.value = true
  try {
    if (state.value?.draft) {
      await api(`/admin/system/config/drafts/${state.value.draft.id}`, {
        method: 'PATCH',
        body: { configData: { ...form }, changeReason: changeReason.value }
      })
    } else {
      await api('/admin/system/config/drafts', {
        method: 'POST',
        body: { configData: { ...form }, changeReason: changeReason.value }
      })
    }
    await alertDialog('配置草稿已保存（未发布前不影响线上业务）')
    await loadConfig()
  } catch (err) {
    await alertDialog(err.message || '保存草稿失败')
  } finally {
    saving.value = false
  }
}

const publishDraft = async () => {
  if (!canAdmin('system.config.publish')) return
  if (!state.value?.draft) {
    await alertDialog('请先保存配置草稿')
    return
  }
  saving.value = true
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: 'admin_config_publish',
      targetResource: String(state.value.draft.id),
      title: '发布平台配置二次认证',
      description: `确认发布配置草稿 ${state.value.draft.versionNo}？发布后将立即生效。`
    })
    await api(`/admin/system/config/drafts/${state.value.draft.id}/publish`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: { changeReason: changeReason.value || '发布平台业务配置' }
    })
    await alertDialog('新配置已发布生效')
    await loadConfig()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '发布失败')
  } finally {
    saving.value = false
  }
}

const rollbackVersion = async (ver) => {
  if (!canAdmin('system.config.publish')) return
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: 'admin_config_rollback',
      targetResource: String(ver.id),
      title: '回滚平台配置二次认证',
      description: `确认将平台配置回滚至历史版本 ${ver.versionNo}？`
    })
    await api(`/admin/system/config/versions/${ver.id}/rollback`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: { reason: '后台版本回滚' }
    })
    await loadConfig()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '回滚失败')
  }
}

onMounted(loadConfig)
</script>

<template>
  <div class="cfg-page">
    <div class="top-bar">
      <div class="ver-info">
        <span>当前生效版本：<strong>{{ state?.published?.versionNo || '-' }}</strong></span>
        <span v-if="state?.draft" class="draft-tag">存在未发布草稿：{{ state.draft.versionNo }}</span>
      </div>
      <div class="actions">
        <button type="button" class="default-btn" :disabled="saving || !canAdmin('system.config.edit')" title="需要 system.config.edit 权限" @click="saveDraft">保存草稿</button>
        <button type="button" class="primary-btn" :disabled="saving || !state?.draft || !canAdmin('system.config.publish')" title="需要 system.config.publish 权限" @click="publishDraft">发布生效</button>
      </div>
    </div>

    <div class="cfg-layout">
      <div class="cfg-main">
        <section v-for="(items, groupName) in groupedSchema" :key="groupName" class="panel">
          <h3>{{ groupName }}</h3>
          <div class="fields-grid">
            <div v-for="item in items" :key="item.key" class="field">
              <label>{{ item.label }}</label>
              <input v-if="item.type === 'string'" v-model="form[item.key]" />
              <input v-else-if="item.type === 'int'" v-model.number="form[item.key]" type="number" :min="item.min" :max="item.max" />
              <label v-else class="switch-row">
                <input v-model="form[item.key]" type="checkbox" />
                <span>{{ form[item.key] ? '已开启' : '已关闭' }}</span>
              </label>
            </div>
          </div>
        </section>

        <section class="panel">
          <h3>变更说明</h3>
          <input v-model="changeReason" class="reason-input" placeholder="填写本次配置调整原因（将写入发布历史与审计日志）" />
        </section>
      </div>

      <aside class="cfg-side">
        <section class="panel">
          <h3>受保护安全边界（只读）</h3>
          <ul class="sec-list">
            <li v-for="b in state?.securityBoundary || []" :key="b">{{ b }}</li>
          </ul>
        </section>

        <section class="panel">
          <h3>版本历史</h3>
          <div v-for="v in state?.versions || []" :key="v.id" class="ver-row">
            <div>
              <strong>{{ v.versionNo }}</strong>
              <span class="v-status" :class="v.status">{{ v.status === 'published' ? '生效中' : v.status === 'draft' ? '草稿' : '历史' }}</span>
              <div class="v-time">{{ fmtTime(v.publishedAt || v.createdAt) }}</div>
            </div>
            <button v-if="v.status === 'retired'" type="button" class="link-btn" :disabled="!canAdmin('system.config.publish')" title="需要 system.config.publish 权限" @click="rollbackVersion(v)">回滚</button>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.top-bar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; padding: 14px 18px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.ver-info { display: flex; align-items: center; gap: 12px; font-size: 13.5px; }
.draft-tag { padding: 3px 10px; border-radius: 999px; background: #fffbeb; color: #b45309; font-size: 12px; font-weight: 600; }
.actions { display: flex; gap: 10px; }
.primary-btn { padding: 8px 16px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.primary-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.default-btn { padding: 8px 16px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; color: #475569; font-size: 13px; }

.cfg-layout { display: grid; grid-template-columns: 1fr 340px; gap: 16px; }
.panel { margin-bottom: 16px; padding: 16px 20px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.panel h3 { margin: 0 0 12px; padding-left: 8px; border-left: 3px solid #1677ff; font-size: 14.5px; color: #0f172a; }
.fields-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; }
.field label { display: block; margin-bottom: 6px; color: #334155; font-size: 13px; font-weight: 600; }
.field input[type="text"], .field input:not([type]), .field input[type="number"], .reason-input { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }
.switch-row { display: inline-flex !important; align-items: center; gap: 8px; font-weight: 500 !important; cursor: pointer; }

.sec-list { margin: 0; padding-left: 18px; color: #475569; font-size: 13px; line-height: 1.8; }
.ver-row { display: flex; justify-content: space-between; align-items: center; padding: 10px 0; border-bottom: 1px solid #f1f5f9; font-size: 13px; }
.v-status { margin-left: 8px; padding: 2px 8px; border-radius: 999px; font-size: 11.5px; background: #f1f5f9; color: #64748b; }
.v-status.published { background: #ecfdf5; color: #059669; }
.v-status.draft { background: #fffbeb; color: #b45309; }
.v-time { margin-top: 2px; color: #94a3b8; font-size: 11.5px; }
.link-btn { border: 0; background: transparent; color: #1677ff; font-size: 12.5px; }

@media (max-width: 1180px) {
  .cfg-layout { grid-template-columns: 1fr; }
}
</style>
