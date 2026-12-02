<script setup>
import { computed, onMounted, ref } from 'vue'
import { useAbortable } from '../../../api/useAbortable'

const { run: runApi } = useAbortable()

const sysOverview = ref(null)
const aiOverview = ref(null)
const loading = ref(false)
const errorMsg = ref('')

const loadRuntime = async () => {
  loading.value = true
  errorMsg.value = ''
  try {
    const [sys, ai] = await Promise.all([
      runApi('/admin/system/overview'),
      runApi('/admin/ai/overview', { params: { days: 7 } })
    ])
    if (sys !== null) sysOverview.value = sys
    if (ai !== null) aiOverview.value = ai
  } catch (err) {
    errorMsg.value = err.message || 'AI 运行监控加载失败'
  } finally {
    loading.value = false
  }
}

const aiServices = computed(() =>
  (sysOverview.value?.services || []).filter((s) =>
    ['ai_agent', 'ai_chat_worker', 'ai_eval_worker'].includes(s.id)
  )
)

const runtime = computed(() => aiOverview.value?.runtime || {})

onMounted(loadRuntime)
</script>

<template>
  <div class="runtime-page">
    <div class="toolbar">
      <span class="note">实时复用系统健康探针与 AI Chat 16 项诊断基线</span>
      <button type="button" class="primary-btn" :disabled="loading" @click="loadRuntime">
        {{ loading ? '检测中…' : '刷新监控' }}
      </button>
    </div>

    <div v-if="errorMsg" class="error-banner">{{ errorMsg }}</div>

    <section class="cards-grid">
      <div class="card">
        <div class="k">AI 对话就绪</div>
        <div class="v">{{ runtime.readiness?.aiChatReady ? '就绪' : '未就绪' }}</div>
      </div>
      <div class="card">
        <div class="k">Worker 容量</div>
        <div class="v">{{ runtime.chatWorkerCapacity ?? 0 }}</div>
      </div>
      <div class="card">
        <div class="k">可用执行槽位</div>
        <div class="v">{{ runtime.executionSlotsAvailable ?? 0 }}</div>
      </div>
      <div class="card">
        <div class="k">最旧排队等待</div>
        <div class="v">{{ runtime.oldestQueuedTaskAgeSeconds ?? '无排队' }}</div>
      </div>
    </section>

    <section class="panel">
      <h2>AI 核心组件诊断</h2>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>组件名称</th>
              <th>类型</th>
              <th>状态</th>
              <th>最近检测</th>
              <th>异常原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!aiServices.length">
              <td colspan="5" class="empty">暂无运行监控数据</td>
            </tr>
            <tr v-for="svc in aiServices" :key="svc.id">
              <td><strong>{{ svc.name }}</strong></td>
              <td>{{ svc.type }}</td>
              <td>{{ svc.status }}</td>
              <td>{{ String(svc.lastCheckedAt || '').replace('T', ' ').slice(0, 19) }}</td>
              <td>{{ svc.reason || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.note { color: #64748b; font-size: 13px; }
.primary-btn { padding: 8px 16px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.error-banner { margin-bottom: 16px; padding: 10px 16px; border-radius: 8px; background: #fff1f2; color: #be123c; font-size: 13px; }
.cards-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
.card { padding: 16px 18px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.k { color: #64748b; font-size: 13px; margin-bottom: 8px; }
.v { color: #0f172a; font-size: 20px; font-weight: 700; }
.panel { padding: 16px 0 8px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.panel h2 { margin: 0 20px 12px; font-size: 15px; color: #1e293b; }
table th, table td { height: 46px; padding: 0 12px; border-bottom: 1px solid #edf1f5; font-size: 13px; text-align: left; }
table th { background: #f8fafc; font-weight: 600; }
.empty { text-align: center !important; color: #94a3b8 !important; padding: 24px 0 !important; }
</style>
