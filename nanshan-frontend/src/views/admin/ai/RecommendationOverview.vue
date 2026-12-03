<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useAbortable } from '../../../api/useAbortable'

const { runBatch } = useAbortable()

const days = ref(7)
const overview = ref(null)
const funnel = ref(null)
const loading = ref(false)
const errorMsg = ref('')

const fmtRate = (v) => (v === null || v === undefined ? '暂无数据' : `${(Number(v) * 100).toFixed(1)}%`)
const fmtMs = (v) => (v === null || v === undefined ? '暂无数据' : `${Math.round(Number(v))} ms`)
const fmtNum = (v) => (v === null || v === undefined ? '暂无数据' : Number(v).toLocaleString())
const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '未检测')

const loadOverview = async () => {
  loading.value = true
  errorMsg.value = ''
  try {
    await runBatch(async (req) => {
      const [data, fun] = await Promise.all([
        req('/admin/ai/overview', { params: { days: days.value } }),
        req('/admin/ai/funnel', { params: { days: days.value } })
      ])
      if (data === null || fun === null) return
      overview.value = data
      funnel.value = fun
    })
  } catch (err) {
    errorMsg.value = err.message || 'AI 推荐概览加载失败'
  } finally {
    loading.value = false
  }
}

watch(days, loadOverview)
onMounted(loadOverview)

const metrics = computed(() => overview.value?.metrics || {})
const trends = computed(() => overview.value?.trends || { labels: [], requests: [], completed: [], withResults: [], failed: [] })

const trendMax = computed(() => {
  const all = [
    ...(trends.value.requests || []),
    ...(trends.value.completed || []),
    ...(trends.value.withResults || []),
    ...(trends.value.failed || [])
  ]
  return Math.ceil(Math.max(10, ...all) / 10) * 10
})

const yLabels = computed(() => [1, 0.75, 0.5, 0.25, 0].map((r) => Math.round(trendMax.value * r)))
const labelGap = computed(() => Math.max(1, Math.ceil((trends.value.labels || []).length / 12)))
const labelStepX = computed(() => ((trends.value.labels || []).length > 1 ? 450 / (trends.value.labels.length - 1) : 0))

const createPointList = (values) => {
  if (!values || !values.length) return []
  const step = values.length > 1 ? 450 / (values.length - 1) : 0
  return values.map((v, i) => ({
    x: 52 + step * i,
    y: 188 - (v / trendMax.value) * 168,
    value: v
  }))
}

const createSmoothPath = (values) => {
  const pts = createPointList(values)
  const n = pts.length
  if (n < 2) return ''
  const slopes = []
  for (let i = 0; i < n - 1; i += 1) {
    const dx = pts[i + 1].x - pts[i].x
    slopes.push(dx === 0 ? 0 : (pts[i + 1].y - pts[i].y) / dx)
  }
  const tangents = new Array(n).fill(0)
  tangents[0] = slopes[0]
  tangents[n - 1] = slopes[n - 2]
  for (let i = 1; i < n - 1; i += 1) {
    tangents[i] = slopes[i - 1] * slopes[i] <= 0 ? 0 : (2 * slopes[i - 1] * slopes[i]) / (slopes[i - 1] + slopes[i])
  }
  let d = `M ${pts[0].x.toFixed(2)},${pts[0].y.toFixed(2)}`
  for (let i = 0; i < n - 1; i += 1) {
    const dx = (pts[i + 1].x - pts[i].x) / 3
    d += ` C ${(pts[i].x + dx).toFixed(2)},${(pts[i].y + tangents[i] * dx).toFixed(2)} ${(pts[i + 1].x - dx).toFixed(2)},${(pts[i + 1].y - tangents[i + 1] * dx).toFixed(2)} ${pts[i + 1].x.toFixed(2)},${pts[i + 1].y.toFixed(2)}`
  }
  return d
}

const requestPath = computed(() => createSmoothPath(trends.value.requests))
const completedPath = computed(() => createSmoothPath(trends.value.completed))
const withResultsPath = computed(() => createSmoothPath(trends.value.withResults))
const failedPath = computed(() => createSmoothPath(trends.value.failed))
</script>

<template>
  <div class="ai-overview">
    <div class="toolbar">
      <div class="meta-text">
        <span>统计更新时间：{{ overview?.updatedAt ? fmtTime(overview.updatedAt) : '未检测' }}</span>
        <span>样本量：{{ fmtNum(metrics.requestCount) }} 次推荐请求</span>
      </div>
      <div class="toolbar-actions">
        <select v-model="days" class="window-select">
          <option :value="7">最近 7 天</option>
          <option :value="30">最近 30 天</option>
          <option :value="90">最近 90 天</option>
        </select>
        <button type="button" class="primary-btn" :disabled="loading" @click="loadOverview">
          {{ loading ? '刷新中…' : '刷新' }}
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="error-banner">
      <span>{{ errorMsg }}</span>
      <button type="button" @click="loadOverview">重试</button>
    </div>

    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">AI 推荐请求量</div>
        <div class="kpi-value">{{ fmtNum(metrics.requestCount) }}</div>
        <div class="kpi-sub">统计窗口内持久化的 AI 请求数</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">推荐成功率</div>
        <div class="kpi-value">{{ fmtRate(metrics.successRate) }}</div>
        <div class="kpi-sub">已完成 {{ fmtNum(metrics.completedCount) }} / 请求 {{ fmtNum(metrics.requestCount) }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">有结果请求占比</div>
        <div class="kpi-value">{{ fmtRate(metrics.withResultsRate) }}</div>
        <div class="kpi-sub">至少返回 1 条卡片 / 已完成请求</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">请求点击率</div>
        <div class="kpi-value">{{ fmtRate(metrics.requestClickRate) }}</div>
        <div class="kpi-sub">曝光点击率：{{ fmtRate(metrics.impressionClickRate) }}（待接入曝光事件）</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">合作对接申请率</div>
        <div class="kpi-value muted">{{ fmtRate(metrics.cooperationRate) }}</div>
        <div class="kpi-sub">需归因闭环采集（Batch C）</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">P95 响应耗时</div>
        <div class="kpi-value">{{ fmtMs(metrics.p95LatencyMs) }}</div>
        <div class="kpi-sub">平均耗时：{{ fmtMs(metrics.avgLatencyMs) }}</div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <h2>近 {{ days }} 日推荐趋势</h2>
        <div class="legend">
          <span><i class="dot blue"></i>总请求</span>
          <span><i class="dot green"></i>执行完成</span>
          <span><i class="dot amber"></i>返回结果</span>
          <span><i class="dot red"></i>失败/超时</span>
        </div>
      </div>

      <svg class="trend-svg" viewBox="0 0 540 230" preserveAspectRatio="none">
        <g stroke="#edf1f5" stroke-width="1">
          <line x1="52" y1="20" x2="502" y2="20" />
          <line x1="52" y1="62" x2="502" y2="62" />
          <line x1="52" y1="104" x2="502" y2="104" />
          <line x1="52" y1="146" x2="502" y2="146" />
          <line x1="52" y1="188" x2="502" y2="188" />
        </g>
        <g class="axis" font-size="11">
          <text x="15" y="24">{{ yLabels[0] }}</text>
          <text x="15" y="66">{{ yLabels[1] }}</text>
          <text x="15" y="108">{{ yLabels[2] }}</text>
          <text x="15" y="150">{{ yLabels[3] }}</text>
          <text x="15" y="192">{{ yLabels[4] }}</text>
        </g>
        <path v-if="requestPath" :d="requestPath" fill="none" stroke="#2f80f7" stroke-width="2" stroke-linecap="round" />
        <path v-if="completedPath" :d="completedPath" fill="none" stroke="#10b981" stroke-width="2" stroke-linecap="round" />
        <path v-if="withResultsPath" :d="withResultsPath" fill="none" stroke="#f59e0b" stroke-width="2" stroke-linecap="round" />
        <path v-if="failedPath" :d="failedPath" fill="none" stroke="#ef4444" stroke-width="2" stroke-linecap="round" />
        <g class="axis">
          <template v-for="(label, idx) in trends.labels" :key="label + idx">
            <text v-if="idx % labelGap === 0" :x="52 + labelStepX * idx" y="217" text-anchor="middle" font-size="10">
              {{ label }}
            </text>
          </template>
        </g>
      </svg>
    </section>

    <section class="panel" v-if="funnel?.stages?.length">
      <div class="panel-head">
        <h2>推荐转化漏斗（同口径请求群体）</h2>
      </div>
      <div class="funnel-row">
        <div v-for="st in funnel.stages" :key="st.key" class="funnel-step">
          <span class="f-label">{{ st.label }}</span>
          <strong class="f-val">{{ st.collected ? fmtNum(st.count) : '尚未采集' }}</strong>
        </div>
      </div>
      <p v-if="funnel.dataStatus === 'ok'">
        独立行为量（{{ funnel.attributionWindowDays }} 天归因窗口）
        · 曝光 {{ fmtNum(funnel.rawCounts.impressions) }}
        · 点击 {{ fmtNum(funnel.rawCounts.clicks) }}
        · 合作 {{ fmtNum(funnel.rawCounts.cooperations) }}
      </p>
    </section>

    <section class="panel runtime-bar">
      <div class="panel-head">
        <h2>AI 运行态快照</h2>
      </div>
      <div class="runtime-chips">
        <span class="r-chip" :class="overview?.runtime?.readiness?.aiChatReady ? 'ok' : 'warn'">
          AI 对话就绪：{{ overview?.runtime?.readiness?.aiChatReady ? '是' : '未就绪' }}
        </span>
        <span class="r-chip" :class="overview?.runtime?.agentReachable ? 'ok' : 'warn'">
          Agent 可达：{{ overview?.runtime?.agentReachable ? '正常' : '不可达' }}
        </span>
        <span class="r-chip" :class="overview?.runtime?.chatWorkerAlive ? 'ok' : 'warn'">
          Chat Worker：{{ overview?.runtime?.chatWorkerAlive ? '存活' : '离线' }}
        </span>
        <span class="r-chip">可用执行槽位：{{ overview?.runtime?.executionSlotsAvailable ?? 0 }}</span>
      </div>
    </section>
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

.meta-text {
  display: flex;
  gap: 18px;
  color: #64748b;
  font-size: 13px;
}

.toolbar-actions {
  display: flex;
  gap: 10px;
}

.window-select {
  padding: 7px 12px;
  border: 1px solid #dbe2ec;
  border-radius: 7px;
  background: #ffffff;
  color: #1e293b;
  font-size: 13px;
}

.primary-btn {
  padding: 7px 16px;
  border: 0;
  border-radius: 7px;
  background: #1677ff;
  color: #ffffff;
  font-size: 13px;
}

.error-banner {
  display: flex;
  justify-content: space-between;
  margin-bottom: 16px;
  padding: 10px 16px;
  border: 1px solid #fecdd3;
  border-radius: 8px;
  background: #fff1f2;
  color: #be123c;
  font-size: 13px;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.kpi-card {
  padding: 16px 18px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.kpi-label {
  margin-bottom: 8px;
  color: #64748b;
  font-size: 13px;
}

.kpi-value {
  margin-bottom: 6px;
  color: #0f172a;
  font-size: 22px;
  font-weight: 700;
}

.kpi-value.muted {
  color: #94a3b8;
  font-size: 17px;
}

.kpi-sub {
  color: #94a3b8;
  font-size: 12px;
}

.panel {
  margin-bottom: 16px;
  padding: 18px 20px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.panel-head h2 {
  margin: 0;
  font-size: 15px;
  color: #1e293b;
}

.legend {
  display: flex;
  gap: 14px;
  font-size: 12.5px;
  color: #475569;
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 5px;
  border-radius: 50%;
}

.dot.blue { background: #2f80f7; }
.dot.green { background: #10b981; }
.dot.amber { background: #f59e0b; }
.dot.red { background: #ef4444; }

.trend-svg {
  width: 100%;
  height: 230px;
}

.axis {
  fill: #94a3b8;
}

.runtime-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.r-chip {
  padding: 6px 12px;
  border-radius: 8px;
  background: #f1f5f9;
  color: #334155;
  font-size: 13px;
  font-weight: 500;
}

.r-chip.ok { background: #ecfdf5; color: #059669; }
.r-chip.warn { background: #fffbeb; color: #d97706; }

.funnel-row {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}
.funnel-step {
  padding: 12px 14px;
  border: 1px solid #e8eef5;
  border-radius: 8px;
  background: #f8fafc;
}
.f-label { display: block; color: #64748b; font-size: 12px; margin-bottom: 6px; }
.f-val { color: #0f172a; font-size: 18px; }

@media (max-width: 1180px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
