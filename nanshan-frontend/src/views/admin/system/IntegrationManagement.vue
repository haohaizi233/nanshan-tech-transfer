<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../../../api/client'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog } from '../../../utils/appDialog.js'
import { formatDetailKey, formatDetailValue } from '../../../utils/opsLabels.js'

const { run: runApi } = useAbortable()

const items = ref([])
const loading = ref(false)
const checkingId = ref('')
const checkResults = ref({})

const loadList = async () => {
  loading.value = true
  try {
    const data = await runApi('/admin/system/integrations')
    if (data !== null) items.value = data.list || []
  } finally {
    loading.value = false
  }
}

const runCheck = async (item) => {
  checkingId.value = item.id
  try {
    const res = await api(`/admin/system/integrations/${item.id}/check`, { method: 'POST' })
    checkResults.value[item.id] = res
  } catch (err) {
    await alertDialog(err.message || '检测失败')
  } finally {
    checkingId.value = ''
  }
}

onMounted(loadList)
</script>

<template>
  <div class="integrations-page">
    <div class="note-bar">
      <span>展示第三方服务脱敏配置与投递状态，连通检测不会触发真实短信或邮件外发，绝不暴露 API Key 或密码。</span>
      <button type="button" class="refresh-btn" :disabled="loading" @click="loadList">刷新</button>
    </div>

    <section class="cards-grid">
      <div v-for="item in items" :key="item.id" class="svc-card">
        <div class="svc-head">
          <div>
            <h3>{{ item.name }}</h3>
            <span class="provider">{{ item.provider }}</span>
          </div>
          <span class="pill" :class="item.enabled && item.configured ? 'ok' : 'off'">
            {{ item.enabled && item.configured ? '已配置启用' : '未启用/未配置' }}
          </span>
        </div>
        <p class="summary">{{ item.summary }}</p>
        <div class="kv-list">
          <div v-for="(val, key) in item.details" :key="key" class="kv">
            <span>{{ formatDetailKey(key) }}</span>
            <strong>{{ formatDetailValue(val) }}</strong>
          </div>
        </div>
        <div class="svc-foot">
          <span v-if="checkResults[item.id]" class="check-res">
            {{ checkResults[item.id].message }}
          </span>
          <button
            type="button"
            class="check-btn"
            :disabled="checkingId === item.id"
            @click="runCheck(item)"
          >
            {{ checkingId === item.id ? '检测中…' : '连通检测' }}
          </button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.note-bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 16px; padding: 12px 16px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; color: #64748b; font-size: 13px; }
.refresh-btn { padding: 6px 14px; border: 1px solid #dbe2ec; border-radius: 6px; background: #fff; font-size: 13px; }

.cards-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.svc-card { display: flex; flex-direction: column; padding: 18px 20px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.svc-head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px; }
.svc-head h3 { margin: 0 0 2px; font-size: 15px; color: #0f172a; }
.provider { color: #94a3b8; font-size: 12px; }
.pill { padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.pill.ok { background: #ecfdf5; color: #059669; }
.pill.off { background: #f1f5f9; color: #64748b; }
.summary { margin: 0 0 12px; color: #475569; font-size: 13px; }
.kv-list { flex: 1; margin-bottom: 12px; }
.kv { display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px solid #f1f5f9; font-size: 12.5px; }
.kv span { color: #64748b; }
.kv strong { color: #1e293b; }
.svc-foot { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding-top: 8px; }
.check-res { color: #2563eb; font-size: 12px; }
.check-btn { margin-left: auto; padding: 6px 14px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; color: #1677ff; font-size: 12.5px; font-weight: 500; }

@media (max-width: 1100px) {
  .cards-grid { grid-template-columns: 1fr; }
}
</style>
