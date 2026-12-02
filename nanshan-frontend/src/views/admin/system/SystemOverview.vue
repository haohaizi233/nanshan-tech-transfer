<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useAbortable } from '../../../api/useAbortable'
import { actionLabel, resourceTypeLabel } from '../../../utils/auditLabels.js'
import { formatDetailKey, formatDetailValue } from '../../../utils/opsLabels.js'

const { run: runApi } = useAbortable()

const STATUS_META = {
  healthy: { label: '正常', cls: 'healthy' },
  degraded: { label: '降级运行', cls: 'degraded' },
  unavailable: { label: '不可用', cls: 'unavailable' },
  disabled: { label: '已停用', cls: 'disabled' },
  not_configured: { label: '未配置', cls: 'not-configured' },
  unknown: { label: '未知', cls: 'unknown' }
}

const statusMeta = (status) => STATUS_META[status] || STATUS_META.unknown
const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '未检测')

const overview = ref(null)
const loading = ref(false)
const errorMsg = ref('')
const autoRefresh = ref(false)
let timer = null

const drawerVisible = ref(false)
const selectedService = ref(null)

const loadOverview = async (forceRefresh = false) => {
  loading.value = true
  errorMsg.value = ''
  try {
    const data = await runApi(
      '/admin/system/overview',
      forceRefresh ? { params: { forceRefresh: true } } : undefined
    )
    if (data !== null) overview.value = data
  } catch (err) {
    errorMsg.value = err.message || '系统状态加载失败'
  } finally {
    loading.value = false
  }
}

const toggleAutoRefresh = () => {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
  if (autoRefresh.value) {
    timer = setInterval(() => loadOverview(false), 30000)
  }
}

const openDetail = (svc) => {
  selectedService.value = svc
  drawerVisible.value = true
}

const platformMeta = computed(() => statusMeta(overview.value?.platformStatus || 'unknown'))

const workerChecklist = computed(() => {
  const d = selectedService.value?.details
  if (!d) return []
  if (selectedService.value?.id === 'ai_chat_worker') {
    const boolText = (v) => (v === true ? '正常' : v === false ? '异常' : '未采集')
    return [
      { label: '配置是否正确', value: boolText(d.configReady) },
      { label: '数据库是否可用', value: boolText(d.databaseReady) },
      { label: 'Agent 是否可达', value: boolText(d.agentReachable) },
      { label: '内部协议是否兼容', value: boolText(d.protocolCompatible) },
      { label: '模型是否已配置', value: boolText(d.modelConfigured) },
      { label: 'Worker 心跳', value: d.workerAlive ? (d.heartbeatFresh ? '存活且新鲜' : '存活但陈旧') : '未检测到心跳' },
      { label: '执行容量', value: d.capacity ?? '未采集' },
      { label: '可用执行槽位', value: d.executionSlotsAvailable ?? '未采集' },
      { label: '活跃任务数量', value: d.activeTasks ?? '未采集' },
      { label: '排队任务数量', value: d.queuedTasks ?? '未采集' },
      { label: '最旧排队等待(秒)', value: d.oldestQueuedTaskAgeSeconds ?? '无排队' },
      { label: '最旧运行耗时(秒)', value: d.oldestRunningTaskAgeSeconds ?? '无运行' },
      { label: '最近故障原因', value: d.lastFailureReason || '无' },
      { label: '最近检测时间', value: fmtTime(d.checkedAt) }
    ]
  }
  return Object.entries(d).map(([k, v]) => ({
    label: formatDetailKey(k),
    value: formatDetailValue(v)
  }))
})

onMounted(() => loadOverview(false))
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="system-overview">
    <div class="toolbar">
      <span class="checked-time">
        最近检测：{{ overview?.checkedAt ? fmtTime(overview.checkedAt) : '未检测' }}
      </span>
      <div class="toolbar-actions">
        <label class="auto-check">
          <input v-model="autoRefresh" type="checkbox" @change="toggleAutoRefresh" />
          每 30 秒自动刷新
        </label>
        <button type="button" class="primary-btn" :disabled="loading" @click="loadOverview(true)">
          {{ loading ? '检测中…' : '刷新状态' }}
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="error-banner">
      <span>{{ errorMsg }}</span>
      <button type="button" @click="loadOverview(true)">重试</button>
    </div>

    <section class="cards-grid">
      <div class="metric-card">
        <div class="card-label">平台运行状态</div>
        <div class="card-value">
          <span class="status-pill" :class="platformMeta.cls">{{ platformMeta.label }}</span>
        </div>
        <div class="card-sub">核心业务就绪：{{ overview?.readiness?.businessReady ? '是' : '未就绪' }}</div>
      </div>

      <div class="metric-card">
        <div class="card-label">核心服务就绪数量</div>
        <div class="card-value">
          {{ overview ? `${overview.readyServices} / ${overview.enabledServices}` : '未检测' }}
        </div>
        <div class="card-sub">共 {{ overview?.totalServices ?? '-' }} 项已纳管服务</div>
      </div>

      <div class="metric-card">
        <div class="card-label">当前待处理异常</div>
        <div class="card-value" :class="{ warn: (overview?.issueCount || 0) > 0 }">
          {{ overview ? overview.issueCount : '未检测' }}
        </div>
        <div class="card-sub">仅统计已启用服务的降级/不可用项</div>
      </div>

      <div class="metric-card">
        <div class="card-label">当前部署版本</div>
        <div class="card-value version-text">{{ overview?.version || '未上报' }}</div>
        <div class="card-sub">
          Schema：{{ overview?.schemaVersion || '未验证' }}
          ({{ overview?.schemaCompatible ? '兼容' : '待校验' }})
        </div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <h2>核心服务运行状态</h2>
      </div>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>服务名称</th>
              <th>服务类型</th>
              <th>状态</th>
              <th>最近检测</th>
              <th>延迟</th>
              <th>异常原因</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading && !overview">
              <td colspan="7" class="empty">正在采集服务健康状态…</td>
            </tr>
            <tr v-else-if="!overview?.services?.length">
              <td colspan="7" class="empty">暂无服务数据</td>
            </tr>
            <tr v-for="svc in overview?.services || []" :key="svc.id">
              <td><strong>{{ svc.name }}</strong></td>
              <td>{{ svc.type }}</td>
              <td>
                <span class="status-pill" :class="statusMeta(svc.status).cls">
                  {{ statusMeta(svc.status).label }}
                </span>
              </td>
              <td>{{ fmtTime(svc.lastCheckedAt) }}</td>
              <td>{{ svc.latencyMs !== null && svc.latencyMs !== undefined ? `${svc.latencyMs} ms` : '—' }}</td>
              <td>{{ svc.reason || '—' }}</td>
              <td>
                <button type="button" class="link-btn" @click="openDetail(svc)">详情</button>
              </td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <section class="panel">
      <div class="panel-head">
        <h2>近期系统事件</h2>
        <span class="panel-note">来自 audit_log 实时审计流</span>
      </div>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>操作人</th>
              <th>事件动作</th>
              <th>对象类型</th>
              <th>对象ID</th>
              <th>Request ID</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!overview?.recentEvents?.length">
              <td colspan="6" class="empty">暂无系统事件记录</td>
            </tr>
            <tr v-for="ev in overview?.recentEvents || []" :key="ev.id">
              <td>{{ ev.actorUserNo || '系统' }}</td>
              <td>{{ actionLabel(ev.action) }}</td>
              <td>{{ resourceTypeLabel(ev.resourceType) }}</td>
              <td>{{ ev.resourceId ?? '-' }}</td>
              <td>{{ ev.requestId || '-' }}</td>
              <td>{{ fmtTime(ev.createdAt) }}</td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <div v-if="drawerVisible" class="drawer-mask" @click.self="drawerVisible = false">
      <aside class="drawer">
        <div class="drawer-head">
          <div>
            <h3>{{ selectedService?.name }} — 诊断详情</h3>
            <span class="status-pill" :class="statusMeta(selectedService?.status).cls">
              {{ statusMeta(selectedService?.status).label }}
            </span>
          </div>
          <button type="button" class="close-btn" @click="drawerVisible = false">×</button>
        </div>
        <div class="drawer-body">
          <div class="detail-row">
            <span class="detail-k">服务类型</span>
            <span class="detail-v">{{ selectedService?.type }}</span>
          </div>
          <div class="detail-row">
            <span class="detail-k">异常说明</span>
            <span class="detail-v">{{ selectedService?.reason || '无异常' }}</span>
          </div>
          <h4 class="sub-title">实时探针清单</h4>
          <div class="check-list">
            <div v-for="item in workerChecklist" :key="item.label" class="check-item">
              <span class="check-k">{{ item.label }}</span>
              <span class="check-v">{{ item.value }}</span>
            </div>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.checked-time {
  color: #64748b;
  font-size: 13px;
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 14px;
}

.auto-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #475569;
  font-size: 13px;
  cursor: pointer;
}

.primary-btn {
  padding: 8px 16px;
  border: 0;
  border-radius: 7px;
  background: #1677ff;
  color: #ffffff;
  font-size: 13px;
  font-weight: 500;
}

.primary-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
  padding: 10px 16px;
  border: 1px solid #fecdd3;
  border-radius: 8px;
  background: #fff1f2;
  color: #be123c;
  font-size: 13px;
}

.error-banner button {
  padding: 4px 12px;
  border: 1px solid #fda4af;
  border-radius: 6px;
  background: #ffffff;
  color: #be123c;
}

.cards-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.metric-card {
  padding: 16px 18px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.card-label {
  margin-bottom: 10px;
  color: #64748b;
  font-size: 13px;
}

.card-value {
  margin-bottom: 6px;
  color: #0f172a;
  font-size: 22px;
  font-weight: 700;
}

.card-value.warn {
  color: #dc2626;
}

.version-text {
  font-size: 18px;
}

.card-sub {
  color: #94a3b8;
  font-size: 12px;
}

.panel {
  margin-bottom: 16px;
  padding: 16px 0 8px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px 12px;
}

.panel-head h2 {
  margin: 0;
  color: #1e293b;
  font-size: 15px;
  font-weight: 600;
}

.panel-note {
  color: #94a3b8;
  font-size: 12px;
}

table th,
table td {
  height: 48px;
  padding: 0 12px;
  border-bottom: 1px solid #edf1f5;
  font-size: 13px;
  text-align: left;
  color: #334155;
}

table th {
  color: #1e293b;
  font-weight: 600;
  background: #f8fafc;
}

.empty {
  text-align: center !important;
  color: #94a3b8 !important;
  padding: 28px 0 !important;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.status-pill.healthy { background: #ecfdf5; color: #059669; }
.status-pill.degraded { background: #fffbeb; color: #d97706; }
.status-pill.unavailable { background: #fff1f2; color: #e11d48; }
.status-pill.disabled { background: #f1f5f9; color: #64748b; }
.status-pill.not-configured { background: #eff6ff; color: #2563eb; }
.status-pill.unknown { background: #f8fafc; color: #94a3b8; }

.link-btn {
  border: 0;
  background: transparent;
  color: #1677ff;
  font-size: 13px;
}

.drawer-mask {
  position: fixed;
  inset: 0;
  z-index: 600;
  display: flex;
  justify-content: flex-end;
  background: rgba(15, 23, 42, 0.36);
}

.drawer {
  width: 500px;
  max-width: 92vw;
  height: 100%;
  display: flex;
  flex-direction: column;
  background: #ffffff;
  box-shadow: -12px 0 36px rgba(15, 23, 42, 0.16);
}

.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 22px;
  border-bottom: 1px solid #edf1f5;
}

.drawer-head h3 {
  margin: 0 0 6px;
  font-size: 16px;
  color: #0f172a;
}

.close-btn {
  border: 0;
  background: transparent;
  font-size: 24px;
  color: #94a3b8;
}

.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: 18px 22px;
}

.detail-row {
  display: flex;
  justify-content: space-between;
  padding: 10px 0;
  border-bottom: 1px solid #f1f5f9;
  font-size: 13px;
}

.detail-k { color: #64748b; }
.detail-v { color: #0f172a; font-weight: 500; text-align: right; max-width: 65%; }

.sub-title {
  margin: 18px 0 10px;
  padding-left: 8px;
  border-left: 3px solid #1677ff;
  font-size: 14px;
  color: #0f172a;
}

.check-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.check-item {
  display: flex;
  justify-content: space-between;
  padding: 10px 12px;
  border: 1px solid #e8eef5;
  border-radius: 8px;
  background: #f8fafc;
  font-size: 13px;
}

.check-k { color: #475569; }
.check-v { color: #0f172a; font-weight: 600; text-align: right; max-width: 60%; word-break: break-word; }

@media (max-width: 1180px) {
  .cards-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
