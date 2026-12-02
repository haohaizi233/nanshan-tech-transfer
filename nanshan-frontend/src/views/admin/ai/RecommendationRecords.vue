<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useAbortable } from '../../../api/useAbortable'

const { run: runApi } = useAbortable()

const STATUS_META = {
  queued: { label: '排队中', cls: 'queued' },
  running: { label: '执行中', cls: 'running' },
  completed: { label: '执行成功', cls: 'completed' },
  no_results: { label: '无匹配结果', cls: 'no-results' },
  failed: { label: '执行失败', cls: 'failed' },
  timeout: { label: '超时', cls: 'failed' },
  unknown: { label: '未知', cls: 'unknown' }
}

const statusMeta = (s) => STATUS_META[s] || STATUS_META.unknown
const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const filters = reactive({ keyword: '', status: '' })
const rows = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const totalPages = ref(1)
const loading = ref(false)
const errorMsg = ref('')

const drawerVisible = ref(false)
const detailLoading = ref(false)
const detail = ref(null)

const loadList = async () => {
  loading.value = true
  errorMsg.value = ''
  try {
    const data = await runApi('/admin/ai/recommendations', {
      params: {
        page: page.value,
        pageSize: pageSize.value,
        status: filters.status,
        keyword: filters.keyword.trim()
      }
    })
    if (data !== null) {
      rows.value = data.list || []
      total.value = data.total || 0
      totalPages.value = data.totalPages || 1
    }
  } catch (err) {
    errorMsg.value = err.message || '推荐记录加载失败'
  } finally {
    loading.value = false
  }
}

const search = () => {
  page.value = 1
  loadList()
}

const reset = () => {
  filters.keyword = ''
  filters.status = ''
  page.value = 1
  loadList()
}

const goPage = (p) => {
  if (p < 1 || p > totalPages.value || p === page.value) return
  page.value = p
  loadList()
}

const openDetail = async (turnId) => {
  drawerVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    const data = await runApi(`/admin/ai/recommendations/${encodeURIComponent(turnId)}`)
    if (data !== null) detail.value = data
  } catch (err) {
    detail.value = { error: err.message || '加载失败' }
  } finally {
    detailLoading.value = false
  }
}

onMounted(loadList)
</script>

<template>
  <div class="records-page">
    <section class="filter-bar">
      <input
        v-model="filters.keyword"
        class="kw-input"
        placeholder="搜索请求编号 (turnId) 或需求摘要"
        @keyup.enter="search"
      />
      <select v-model="filters.status" class="status-select">
        <option value="">全部状态</option>
        <option value="completed">执行成功</option>
        <option value="running">执行中</option>
        <option value="queued">排队中</option>
        <option value="failed">执行失败</option>
      </select>
      <button type="button" class="primary-btn" @click="search">查询</button>
      <button type="button" class="default-btn" @click="reset">重置</button>
    </section>

    <div v-if="errorMsg" class="error-banner">
      <span>{{ errorMsg }}</span>
      <button type="button" @click="loadList">重试</button>
    </div>

    <section class="table-card">
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>推荐编号</th>
              <th>需求摘要</th>
              <th>推荐场景</th>
              <th>结果数</th>
              <th>执行状态</th>
              <th>执行耗时</th>
              <th>执行模式</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading && !rows.length">
              <td colspan="9" class="empty">加载中…</td>
            </tr>
            <tr v-else-if="!rows.length">
              <td colspan="9" class="empty">暂无推荐记录</td>
            </tr>
            <tr v-for="item in rows" :key="item.turnId">
              <td>{{ item.turnId }}</td>
              <td>{{ item.querySummary || '-' }}</td>
              <td>{{ item.scene }}</td>
              <td>{{ item.resultCount }}</td>
              <td>
                <span class="status-pill" :class="statusMeta(item.status).cls">
                  {{ statusMeta(item.status).label }}
                </span>
              </td>
              <td>{{ item.latencyMs !== null && item.latencyMs !== undefined ? `${item.latencyMs} ms` : '—' }}</td>
              <td>{{ item.executionMode }}</td>
              <td>{{ fmtTime(item.createdAt) }}</td>
              <td>
                <button type="button" class="link-btn" @click="openDetail(item.turnId)">查看详情</button>
              </td>
            </tr>
          </tbody>
        </table>
      </SmartTable>

      <div class="pagination">
        <span>共 {{ total }} 条</span>
        <button type="button" :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
        <span>第 {{ page }} / {{ totalPages }} 页</span>
        <button type="button" :disabled="page >= totalPages" @click="goPage(page + 1)">下一页</button>
      </div>
    </section>

    <div v-if="drawerVisible" class="drawer-mask" @click.self="drawerVisible = false">
      <aside class="drawer">
        <div class="drawer-head">
          <h3>推荐执行详情</h3>
          <button type="button" class="close-btn" @click="drawerVisible = false">×</button>
        </div>
        <div class="drawer-body">
          <p v-if="detailLoading" class="state">加载中…</p>
          <p v-else-if="detail?.error" class="state err">{{ detail.error }}</p>
          <template v-else-if="detail">
            <div class="section">
              <h4>任务基本信息</h4>
              <div class="kv-grid">
                <div><span>Turn ID</span><strong>{{ detail.turnId }}</strong></div>
                <div><span>推荐场景</span><strong>{{ detail.scene }}</strong></div>
                <div><span>任务状态</span><strong>{{ statusMeta(detail.status).label }}</strong></div>
                <div><span>执行模式</span><strong>{{ detail.executionMode }}</strong></div>
                <div><span>执行耗时</span><strong>{{ detail.latencyMs ? `${detail.latencyMs} ms` : '未采集' }}</strong></div>
                <div><span>策略版本</span><strong>{{ detail.strategyVersion === 'uncollected' ? '未采集' : detail.strategyVersion }}</strong></div>
                <div><span>创建时间</span><strong>{{ fmtTime(detail.createdAt) }}</strong></div>
                <div><span>完成时间</span><strong>{{ fmtTime(detail.updatedAt) }}</strong></div>
              </div>
            </div>

            <div class="section">
              <h4>脱敏需求摘要 & Query Plan</h4>
              <p class="prose">{{ detail.querySummary || '-' }}</p>
              <p class="note">Query Plan 结构化字段：{{ detail.queryPlanStatus === 'uncollected' ? '未采集（历史轮次未写入）' : detail.queryPlanStatus }}</p>
            </div>

            <div class="section">
              <h4>最终推荐结果（{{ detail.resultCount }} 条）</h4>
              <p v-if="!detail.results?.length" class="note">本次未返回推荐卡片</p>
              <div v-else class="card-list">
                <div v-for="(c, idx) in detail.results" :key="idx" class="res-card">
                  <div class="res-title">#{{ idx + 1 }} {{ c.title || c.name || '未命名资源' }}</div>
                  <div class="res-meta">{{ c.type || c.targetType || '-' }} · {{ c.orgName || c.institutionName || '-' }}</div>
                  <div v-if="c.reason || c.matchReason" class="res-reason">{{ c.reason || c.matchReason }}</div>
                </div>
              </div>
            </div>

            <div class="section">
              <h4>技术诊断</h4>
              <p class="note">当前阶段：{{ detail.stage === 'uncollected' ? '未采集' : detail.stage }}</p>
              <p class="note">阶段时间线：{{ detail.stageTraceStatus === 'uncollected' ? '未采集' : detail.stageTraceStatus }}</p>
              <p v-if="detail.errorCode || detail.errorMessage" class="err-box">
                错误码：{{ detail.errorCode || '-' }} | {{ detail.errorMessage || '-' }}
              </p>
            </div>
          </template>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 16px;
  padding: 14px 16px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.kw-input {
  flex: 1;
  min-width: 240px;
  padding: 8px 12px;
  border: 1px solid #dbe2ec;
  border-radius: 7px;
  font-size: 13px;
}

.status-select {
  padding: 8px 12px;
  border: 1px solid #dbe2ec;
  border-radius: 7px;
  background: #ffffff;
  font-size: 13px;
}

.primary-btn {
  padding: 8px 16px;
  border: 0;
  border-radius: 7px;
  background: #1677ff;
  color: #ffffff;
  font-size: 13px;
}

.default-btn {
  padding: 8px 16px;
  border: 1px solid #dbe2ec;
  border-radius: 7px;
  background: #ffffff;
  color: #475569;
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

.table-card {
  padding-top: 8px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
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
  background: #f8fafc;
  color: #1e293b;
  font-weight: 600;
}

.empty {
  text-align: center !important;
  color: #94a3b8 !important;
  padding: 28px 0 !important;
}

.status-pill {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}
.status-pill.completed { background: #ecfdf5; color: #059669; }
.status-pill.no-results { background: #eff6ff; color: #2563eb; }
.status-pill.running, .status-pill.queued { background: #fffbeb; color: #d97706; }
.status-pill.failed { background: #fff1f2; color: #e11d48; }
.status-pill.unknown { background: #f1f5f9; color: #64748b; }

.link-btn {
  border: 0;
  background: transparent;
  color: #1677ff;
  font-size: 13px;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 18px;
  font-size: 13px;
  color: #475569;
}

.pagination button {
  padding: 5px 12px;
  border: 1px solid #dbe2ec;
  border-radius: 6px;
  background: #ffffff;
}

.pagination button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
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
  width: 560px;
  max-width: 94vw;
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

.drawer-head h3 { margin: 0; font-size: 16px; color: #0f172a; }
.close-btn { border: 0; background: transparent; font-size: 24px; color: #94a3b8; }

.drawer-body {
  flex: 1;
  overflow-y: auto;
  padding: 18px 22px;
}

.section {
  margin-bottom: 18px;
  padding: 14px 16px;
  border: 1px solid #e8eef5;
  border-radius: 10px;
  background: #f8fafc;
}

.section h4 {
  margin: 0 0 10px;
  padding-left: 8px;
  border-left: 3px solid #1677ff;
  font-size: 14px;
  color: #0f172a;
}

.kv-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
  font-size: 13px;
}

.kv-grid span { display: block; color: #64748b; font-size: 12px; }
.kv-grid strong { color: #0f172a; word-break: break-all; }

.prose { margin: 0 0 8px; color: #1e293b; font-size: 13.5px; line-height: 1.65; }
.note { margin: 4px 0; color: #64748b; font-size: 12.5px; }

.card-list { display: flex; flex-direction: column; gap: 8px; }
.res-card { padding: 10px 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #ffffff; }
.res-title { font-size: 13.5px; font-weight: 600; color: #0f172a; margin-bottom: 4px; }
.res-meta { font-size: 12px; color: #64748b; }
.res-reason { margin-top: 4px; font-size: 12.5px; color: #334155; }

.err-box { margin-top: 8px; padding: 8px 10px; border-radius: 6px; background: #fff1f2; color: #be123c; font-size: 12.5px; }
.state { text-align: center; color: #64748b; padding: 30px 0; }
.state.err { color: #be123c; }
</style>
