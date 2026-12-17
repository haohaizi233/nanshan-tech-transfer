<script setup>
/**
 * AI 运行监控（Batch F 升级）。
 *
 * - 实时健康：/health/realtime 的熔断 / 恢复 / 密钥可用性，只信任真实采集（未采集如实标注）。
 * - 事件业务化文案：错误分类与健康事件都映射为可操作中文（runtimeErrorMessages），
 *   不把原始技术串直接展示给管理员。
 * - 用量与明细按权限脱敏：ai.health.read / ai.usage.read 分别控制区块。
 * - 历史 24 小时成功率不直接等价于实时健康状态，两块分开呈现。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { useAbortable } from '../../../api/useAbortable'
import { useAiRuntimeConfig } from '../../../composables/ai-runtime/useAiRuntimeConfig'
import { useAiRuntimeHealth } from '../../../composables/ai-runtime/useAiRuntimeHealth'
import { deriveRuntimeStatus, statusMeta } from '../../../utils/ai-runtime/modelStatus.js'
import { describeHealthEvent, errorMeta, formatRetryAfter } from '../../../utils/ai-runtime/runtimeErrorMessages.js'
import AiStatusChip from '../../../components/admin/ai-runtime/AiStatusChip.vue'

const { runBatch, nextSeq, isLatest } = useAbortable()
const requests = useAbortable()
const config = useAiRuntimeConfig({ requests })
const health = useAiRuntimeHealth({ config })

const STATUS_META = {
  healthy: { label: '正常', cls: 'healthy' },
  degraded: { label: '降级运行', cls: 'degraded' },
  unavailable: { label: '不可用', cls: 'unavailable' },
  disabled: { label: '已停用', cls: 'disabled' },
  not_configured: { label: '未配置', cls: 'not-configured' },
  unknown: { label: '未知', cls: 'unknown' },
}
const statusMetaOf = (s) => STATUS_META[s] || STATUS_META.unknown

const sysOverview = ref(null)
const aiOverview = ref(null)
const usage = ref(null)
const governed = ref(null)
const governedEvents = ref([])
const governedUsage = ref([])
const governanceError = ref('')
const governanceRequests = useAbortable()
const attemptPercent = (row) => (row.attempts ? `${((row.successes * 100) / row.attempts).toFixed(1)}%` : '暂未采集')
const ms = (value) => (value == null ? '暂未采集' : `${Math.round(value)} ms`)
const formatTime = (value) => {
  if (!value) return ''
  try {
    return new Date(value).toLocaleString()
  } catch {
    return String(value)
  }
}

const canHealthRead = computed(() => canAdmin('ai.health.read'))
const canUsageRead = computed(() => canAdmin('ai.usage.read'))

/** 运行事件 → 业务化句子（健康事件 / 错误分类分开映射） */
function eventText(row) {
  const isHealthEvent = String(row.llm_call_id || '').startsWith('health-')
    || row.status === 'circuit_open' || row.status === 'circuit_recovered'
  if (isHealthEvent) return describeHealthEvent(row.status, row.error_category)
  const category = row.error_category || row.fallback_reason
  if (row.status === 'succeeded' && row.fallback_reason) {
    return `因「${errorMeta(row.fallback_reason).label}」自动切换备用模型`
  }
  return category ? errorMeta(category).label : '服务事件'
}

/** 实时模型行 → 三维中的「运行状态」 */
function runtimeStatusOf(row) {
  const status = deriveRuntimeStatus(row, {
    lastErrorCategory: row.usableCredentials === 0 ? 'credential_invalid' : null,
  })
  return statusMeta(status, 'runtime')
}

function circuitText(row) {
  if (row.circuit === 'cooling') return `冷却中${row.retryAt ? `，${formatRetryAfter((new Date(row.retryAt) - Date.now()) / 1000)}` : ''}`
  if (row.circuit === 'probing') return '恢复探测中'
  if (row.circuit === 'open') return '已暂停调用'
  if (row.circuit === 'closed') return '正常'
  return '尚未采集'
}

async function loadGoverned() {
  if (!canAdmin('ai.model.read') || !canHealthRead.value) return
  governanceError.value = ''
  try {
    await governanceRequests.runBatch(async (req, ctx) => {
      const base = '/admin/ai/runtime'
      const flags = await req(base + '/config', { skipErrorToast: true })
      if (!flags?.enabled || !ctx.isCurrent()) return
      const [healthData, events, tokens] = await Promise.all([
        req(base + '/health', { skipErrorToast: true }),
        req(base + '/events', { skipErrorToast: true }),
        canUsageRead.value ? req(base + '/usage', { skipErrorToast: true }) : null,
      ])
      if (ctx.isCurrent()) {
        governed.value = healthData
        governedEvents.value = events || []
        governedUsage.value = tokens?.models || []
      }
    })
    if (config.enabled.value) {
      await Promise.all([health.loadRealtime(), health.loadEvents({ limit: 20 })])
      health.startPolling()
    }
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
        req('/admin/ai/usage', { params: { days: 7 } }),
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
    ['ai_agent', 'ai_chat_worker', 'ai_eval_worker'].includes(s.id)))

const runtime = computed(() => aiOverview.value?.runtime || {})
const realtimeModels = computed(() => health.realtime.value?.models || [])
const realtimeProviders = computed(() => health.realtime.value?.providers || [])
const coolingProviders = computed(() => realtimeProviders.value.filter((row) => row.cooling))

onMounted(loadRuntime)
onBeforeUnmount(() => {
  health.dispose()
})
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

    <!-- 实时运行状态（只信任真实采集） -->
    <section v-if="canHealthRead" class="panel">
      <h2>实时运行状态</h2>
      <p class="note">
        {{ health.realtime.value?.configSource === 'active' ? '基于当前生产配置' : '当前尚未发布生产配置，基于草稿观测' }}
        <span v-if="health.realtime.value?.observedAt"> · 观测于 {{ formatTime(health.realtime.value.observedAt) }}</span>
      </p>
      <p v-if="!realtimeModels.length" class="empty">尚未采集到运行数据（模型发布并产生调用后显示）</p>
      <div v-else class="table-scroll">
        <table>
          <thead>
            <tr><th>模型</th><th>运行状态</th><th>熔断情况</th><th>连续失败</th><th>可用密钥</th><th>最近观测</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in realtimeModels" :key="row.modelId">
              <td>{{ config.modelNameById(row.modelId) }}</td>
              <td><AiStatusChip :label="runtimeStatusOf(row).label" :tone="runtimeStatusOf(row).tone" /></td>
              <td>{{ circuitText(row) }}</td>
              <td>{{ row.failures ?? '—' }}</td>
              <td>
                {{ row.usableCredentials }} 把
                <AiStatusChip v-if="row.usableCredentials === 0" label="需要处理" tone="danger" />
              </td>
              <td>{{ formatTime(row.observedAt) || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="coolingProviders.length" class="note-banner">
        服务冷却中：{{ coolingProviders.map(row => config.modelNameById(row.providerId)).join('、') }}
      </p>
    </section>

    <!-- 近 24 小时统计（历史口径，不等价于实时健康） -->
    <section v-if="governed" class="panel governed">
      <h2>模型服务 · 近 24 小时</h2>
      <p class="note">历史成功率不直接代表当前实时状态；实时状态见上方「实时运行状态」。</p>
      <p v-if="!governed.models.length" class="note">暂未采集模型调用数据</p>
      <div v-else class="table-scroll">
        <table>
          <thead><tr><th>模型</th><th>请求次数</th><th>上游成功率</th><th>P50</th><th>P95</th><th>P99</th><th>首段响应 P95</th><th>备用尝试</th></tr></thead>
          <tbody><tr v-for="model in governed.models" :key="model.model_id + model.provider_id">
            <td>{{ config.modelNameById(model.model_id) }}</td><td>{{ model.attempts }}</td><td>{{ attemptPercent(model) }}</td>
            <td>{{ ms(model.p50) }}</td><td>{{ ms(model.p95) }}</td><td>{{ ms(model.p99) }}</td>
            <td>{{ ms(model.first_token_p95) }}</td><td>{{ model.fallback_attempts }}</td>
          </tr></tbody>
        </table>
      </div>
      <details v-if="governedEvents.length"><summary>近期服务异常与切换</summary>
        <ul class="event-list"><li v-for="event in governedEvents.slice(0, 20)" :key="event.llm_call_id">
          {{ formatTime(event.created_at) }} · {{ config.modelNameById(event.model_id) }} · {{ eventText(event) }}
        </li></ul>
      </details>
      <details v-if="canUsageRead && governedUsage.length"><summary>模型 Token 用量</summary>
        <ul class="event-list"><li v-for="item in governedUsage" :key="item.model_id + item.usage_source">
          {{ config.modelNameById(item.model_id) }} · {{ item.total_tokens ?? '暂未采集' }}
          {{ item.usage_source === 'provider_reported' ? '（服务商实报）' : '' }}
        </li></ul>
      </details>
      <p v-if="!canUsageRead" class="note">Token 用量需要用量查看权限（ai.usage.read）。</p>
    </section>

    <!-- 运行事件时间线（业务化文案） -->
    <section v-if="canHealthRead && health.events.value.length" class="panel">
      <h2>运行事件</h2>
      <ul class="event-list">
        <li v-for="row in health.events.value" :key="row.llm_call_id">
          {{ formatTime(row.created_at) }} · {{ config.modelNameById(row.model_id) }} · {{ eventText(row) }}
        </li>
      </ul>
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
                <span class="status-pill" :class="statusMetaOf(svc.status).cls">
                  {{ statusMetaOf(svc.status).label }}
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
.runtime-page { display: grid; gap: var(--admin-space-3); }
.panel {
  background: var(--admin-surface); border: 1px solid var(--admin-border); border-radius: 12px;
  padding: var(--admin-space-4); display: grid; gap: var(--admin-space-2);
}
.panel h2 { margin: 0; font-size: 16px; color: var(--admin-ink); }
.governed .table-scroll { overflow: auto; }
.governed details { margin-top: var(--admin-space-2); }
.governed summary { cursor: pointer; }
.governed th, .governed td { text-align: left; padding: 7px 10px; white-space: nowrap; }

.toolbar { display: flex; justify-content: space-between; align-items: center; }
.note { color: var(--admin-muted); font-size: 13px; margin: 0; }
.error-banner {
  padding: 10px 16px; border-radius: 8px; background: var(--admin-danger-soft);
  color: var(--admin-danger-solid); font-size: 13px;
}
.note-banner {
  padding: 10px 16px; border: 1px solid var(--admin-border); border-radius: 8px;
  background: var(--admin-surface-muted); color: var(--admin-muted); font-size: 13px;
}
.cards-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr)); gap: var(--admin-space-3); }
.card {
  padding: var(--admin-space-4); border: 1px solid var(--admin-border); border-radius: 12px;
  background: var(--admin-surface-solid);
}
.k { color: var(--admin-muted); font-size: 13px; margin-bottom: var(--admin-space-2); }
.v { color: var(--admin-ink); font-size: 20px; font-weight: 700; }
.v.ok { color: var(--admin-success-solid); }
.v.warn { color: var(--admin-warning-solid); }
.v.muted { color: var(--admin-muted); font-size: 16px; }
.status-pill { display: inline-flex; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.status-pill.healthy { background: var(--admin-success-soft); color: var(--admin-success-solid); }
.status-pill.degraded { background: var(--admin-warning-soft); color: var(--admin-warning-solid); }
.status-pill.unavailable { background: var(--admin-danger-soft); color: var(--admin-danger-solid); }
.status-pill.disabled, .status-pill.not-configured, .status-pill.unknown {
  background: var(--admin-surface-muted); color: var(--admin-muted);
}
table th, table td { height: 46px; padding: 0 12px; border-bottom: 1px solid var(--admin-border); font-size: 13px; text-align: left; }
table th { background: var(--admin-table-heading); font-weight: 600; }
.empty { text-align: center !important; color: var(--admin-muted) !important; padding: 24px 0 !important; }
.event-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--admin-space-1); font-size: 13px; }
.table-scroll { overflow: auto; }
</style>
