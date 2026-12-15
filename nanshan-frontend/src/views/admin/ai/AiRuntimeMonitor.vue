<script setup>
import { computed, onMounted, ref } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { useAbortable } from '../../../api/useAbortable'

const { runBatch, nextSeq, isLatest } = useAbortable()

const STATUS_META = {
  healthy: { label: '正常', cls: 'healthy' },
  degraded: { label: '降级运行', cls: 'degraded' },
  unavailable: { label: '不可用', cls: 'unavailable' },
  disabled: { label: '已停用', cls: 'disabled' },
  not_configured: { label: '未配置', cls: 'not-configured' },
  unknown: { label: '未知', cls: 'unknown' }
}
const statusMeta = (s) => STATUS_META[s] || STATUS_META.unknown

const sysOverview = ref(null)
const aiOverview = ref(null)
const usage = ref(null)
const governed = ref(null)
const governedEvents = ref([])
const governedUsage = ref([])
const governanceError = ref('')
const governanceRequests = useAbortable()
const attemptPercent = row => row.attempts ? `${(row.successes * 100 / row.attempts).toFixed(1)}%` : '暂未采集'
const ms = value => value == null ? '暂未采集' : `${Math.round(value)} ms`
const modelHealthLabel = {
  rate_limited: '服务限流', credential_invalid: '访问密钥失效', upstream_unavailable: '上游不可用',
  network_error: '连接中断', timeout: '服务超时', circuit_open: '暂时隔离',
  circuit_recovered: '恢复运行', stream_interrupted: '生成中断', invalid_json: '输出格式异常', content_blocked: '内容处理受限',
}

async function loadGoverned() {
  if (!canAdmin('ai.model.read') || !canAdmin('ai.health.read')) return
  governanceError.value = ''
  try {
    await governanceRequests.runBatch(async (req, ctx) => {
      const base = '/admin/ai/runtime'
      const flags = await req(base + '/config', { skipErrorToast: true })
      if (!flags?.enabled || !ctx.isCurrent()) return
      const [health, events, tokens] = await Promise.all([
        req(base + '/health', { skipErrorToast: true }),
        req(base + '/events', { skipErrorToast: true }),
        canAdmin('ai.usage.read') ? req(base + '/usage', { skipErrorToast: true }) : null,
      ])
      if (ctx.isCurrent()) {
        governed.value = health
        governedEvents.value = events || []
        governedUsage.value = tokens?.models || []
      }
    })
  } catch {
    governanceError.value = '模型运行数据暂时无法读取'
  }
}

const loading = ref(false)
const errorMsg = ref('')

const loadRuntime = async () => {
  void loadGoverned()
  const seq = nextSeq()
  loading.value = true
  errorMsg.value = ''
  try {
    await runBatch(async (req, ctx) => {
      const [sys, ai, usg] = await Promise.all([
        req('/admin/system/overview'),
        req('/admin/ai/overview', { params: { days: 7 } }),
        req('/admin/ai/usage', { params: { days: 7 } })
      ])
      if (!ctx?.isCurrent?.() || sys === null || ai === null || usg === null) return
      sysOverview.value = sys
      aiOverview.value = ai
      usage.value = usg
    })
  } catch (err) {
    if (isLatest(seq)) errorMsg.value = err.message || 'AI 运行监控加载失败'
  } finally {
    if (isLatest(seq)) loading.value = false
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
      <span class="note">实时复用系统健康探针、AI Chat 诊断基线及近 7 日模型调用计量</span>
      <button type="button" class="primary-btn" :disabled="loading" @click="loadRuntime">
        {{ loading ? '检测中…' : '刷新监控' }}
      </button>
    </div>

    <div v-if="errorMsg" class="error-banner">{{ errorMsg }}</div>


    <p v-if="governanceError" role="alert" class="error-banner">{{ governanceError }}</p>
    <section v-if="governed" class="card governed">
      <h2>模型服务 · 近 24 小时</h2>
      <p v-if="!governed.models.length" class="note">暂未采集模型调用数据</p>
      <div v-else class="table-scroll">
        <table>
          <thead><tr><th>模型</th><th>请求次数</th><th>上游成功率</th><th>P50</th><th>P95</th><th>P99</th><th>首段响应 P95</th><th>备用尝试</th></tr></thead>
          <tbody><tr v-for="model in governed.models" :key="model.model_id + model.provider_id">
            <td>{{ model.model_id }}</td><td>{{ model.attempts }}</td><td>{{ attemptPercent(model) }}</td>
            <td>{{ ms(model.p50) }}</td><td>{{ ms(model.p95) }}</td><td>{{ ms(model.p99) }}</td>
            <td>{{ ms(model.first_token_p95) }}</td><td>{{ model.fallback_attempts }}</td>
          </tr></tbody>
        </table>
      </div>
      <details v-if="governedEvents.length"><summary>近期服务异常与切换</summary>
        <ul><li v-for="event in governedEvents.slice(0, 20)" :key="event.llm_call_id">
          {{ new Date(event.created_at).toLocaleString() }} · {{ event.model_id }} ·
          {{ modelHealthLabel[event.status] || modelHealthLabel[event.error_category || event.fallback_reason] || '服务事件' }}
          {{ event.fallback_reason && event.status === 'succeeded' ? ' · 已接管' : '' }}
        </li></ul>
      </details>
      <details v-if="governedUsage.length"><summary>模型 Token 用量</summary>
        <ul><li v-for="item in governedUsage" :key="item.model_id + item.usage_source">
          {{ item.model_id }} · {{ item.total_tokens ?? '暂未采集' }}
          {{ item.usage_source === 'provider_reported' ? '（服务商实报）' : '' }}
        </li></ul>
      </details>
    </section>

    <section class="cards-grid">
      <div class="card">
        <div class="k">AI 对话就绪</div>
        <div class="v" :class="runtime.readiness?.aiChatReady ? 'ok' : 'warn'">
          {{ aiOverview ? (runtime.readiness?.aiChatReady ? '就绪' : '未就绪') : '检测中' }}
        </div>
      </div>
      <div class="card">
        <div class="k">Worker 容量 / 空闲槽位</div>
        <div class="v">{{ runtime.chatWorkerCapacity ?? 0 }} / {{ runtime.executionSlotsAvailable ?? 0 }}</div>
      </div>
      <div class="card">
        <div class="k">近 7 日对话 / 评价任务</div>
        <div class="v">{{ usage?.chatTurns ?? 0 }} / {{ usage?.evaluationTasks ?? 0 }}</div>
      </div>
      <div class="card">
        <div class="k">Token 用量来源</div>
        <div class="v muted">{{ usage?.dataStatus === 'degraded' ? '暂不可用' : usage?.usageSource === 'provider_reported' ? '服务商实报' : '未采集' }}</div>
        <div v-if="usage?.dataStatus === 'ok'">Token {{ usage.totalTokens ?? '未知' }} · 实报 {{ usage.reportedCalls }}/{{ usage.totalCalls }} 次</div>
      </div>
    </section>

    <div v-if="usage?.note" class="note-banner">{{ usage.note }}</div>
    <div v-if="usage?.outbox" class="note-banner">
      计量同步 {{ { ok: '正常', delayed: '延迟', degraded: '降级', unavailable: '不可用' }[usage.outbox.status] }}
      · 待同步 {{ usage.outbox.pending ?? '未知' }}
      · 待定 {{ usage.outbox.deferred ?? '未知' }}
      <span v-if="usage.outbox.oldestReadySeconds != null">· 最久待同步 {{ usage.outbox.oldestReadySeconds }} 秒</span>
      <span v-if="usage.outbox.lastSuccessAt">· 最近入库确认 {{ new Date(usage.outbox.lastSuccessAt * 1000).toLocaleString('zh-CN') }}</span>
      · 持久化失败 {{ usage.outbox.persistenceFailures ?? '未知' }}
    </div>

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
              <td colspan="5" class="empty">{{ loading ? '加载中…' : '暂无运行监控数据' }}</td>
            </tr>
            <tr v-for="svc in aiServices" :key="svc.id">
              <td><strong>{{ svc.name }}</strong></td>
              <td>{{ svc.type }}</td>
              <td>
                <span class="status-pill" :class="statusMeta(svc.status).cls">
                  {{ statusMeta(svc.status).label }}
                </span>
              </td>
              <td>{{ String(svc.lastCheckedAt || '').replace('T', ' ').slice(0, 19) || '未检测' }}</td>
              <td>{{ svc.reason || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>
  </div>
</template>

<style scoped>
.governed h2 { font-size: 16px; margin: 0 0 12px; }
.governed .table-scroll { overflow: auto; }
.governed details { margin-top: 12px; }
.governed summary { cursor: pointer; }
.governed th, .governed td { text-align: left; padding: 7px 10px; white-space: nowrap; }

.toolbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.note { color: #64748b; font-size: 13px; }
.primary-btn { padding: 8px 16px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.error-banner { margin-bottom: 16px; padding: 10px 16px; border-radius: 8px; background: #fff1f2; color: #be123c; font-size: 13px; }
.note-banner { margin-bottom: 16px; padding: 10px 16px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; color: #475569; font-size: 13px; }
.cards-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
.card { padding: 16px 18px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.k { color: #64748b; font-size: 13px; margin-bottom: 8px; }
.v { color: #0f172a; font-size: 20px; font-weight: 700; }
.v.ok { color: #059669; }
.v.warn { color: #d97706; }
.v.muted { color: #64748b; font-size: 16px; }
.panel { padding: 16px 0 8px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.panel h2 { margin: 0 20px 12px; font-size: 15px; color: #1e293b; }
.status-pill { display: inline-flex; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.status-pill.healthy { background: #ecfdf5; color: #059669; }
.status-pill.degraded { background: #fffbeb; color: #d97706; }
.status-pill.unavailable { background: #fff1f2; color: #e11d48; }
.status-pill.disabled, .status-pill.not-configured, .status-pill.unknown { background: #f1f5f9; color: #64748b; }
table th, table td { height: 46px; padding: 0 12px; border-bottom: 1px solid #edf1f5; font-size: 13px; text-align: left; }
table th { background: #f8fafc; font-weight: 600; }
.empty { text-align: center !important; color: #94a3b8 !important; padding: 24px 0 !important; }
</style>
