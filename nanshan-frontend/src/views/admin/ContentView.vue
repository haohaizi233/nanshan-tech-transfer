<script setup>
import { computed, onMounted, reactive, ref } from 'vue'

import { api } from '../../api/client'
import { showToast } from '../../utils/toast.js'
import { confirmDialog } from '../../utils/appDialog.js'

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const DECISION_LABELS = {
  PASS: '放行',
  REVIEW: '转人工',
  BLOCK: '拦截'
}
const REPORT_STATUS_LABELS = {
  PENDING: '待复核',
  ACCEPTED: '举报成立',
  REJECTED: '举报不成立'
}
const REASON_LABELS = {
  spam: '垃圾广告',
  illegal: '违法违规',
  infringement: '侵权',
  false_info: '虚假信息',
  harassment: '骚扰辱骂',
  other: '其他'
}
const TARGET_LABELS = {
  achievement: '成果',
  demand: '需求',
  manual_probe: '审核自测'
}

const activeTab = ref('records')
const summary = ref({
  total: 0,
  passCount: 0,
  reviewCount: 0,
  blockCount: 0,
  pendingReports: 0,
  activeWords: 0
})
const message = ref('')

const records = reactive({ list: [], total: 0, page: 1, pageSize: 10, totalPages: 1 })
const words = reactive({ list: [], total: 0, page: 1, pageSize: 10, totalPages: 1 })
const reports = reactive({ list: [], total: 0, page: 1, pageSize: 10, totalPages: 1 })

const filters = reactive({
  decision: '',
  targetType: '',
  keyword: '',
  reportStatus: ''
})
const wordForm = reactive({ word: '', category: 'other', level: 'REVIEW' })
const probeText = ref('')
const probeResult = ref(null)
const handleDraft = reactive({ id: null, action: 'accept', note: '' })
const busy = ref(false)

const summaryCards = computed(() => [
  { label: '自动审核（30 天）', value: summary.value.total, tone: 'neutral' },
  { label: '放行', value: summary.value.passCount, tone: 'pass' },
  { label: '转人工', value: summary.value.reviewCount, tone: 'review' },
  { label: '拦截', value: summary.value.blockCount, tone: 'block' },
  { label: '待复核举报', value: summary.value.pendingReports, tone: 'review' },
  { label: '生效关键词', value: summary.value.activeWords, tone: 'neutral' }
])

const setNotice = (text) => {
  message.value = text
  if (text) showToast(text)
}

const loadSummary = async () => {
  try {
    summary.value = await api('/admin/moderation/summary')
  } catch (error) {
    setNotice(error.message || '治理概览加载失败')
  }
}

const loadRecords = async () => {
  try {
    const data = await api('/admin/moderation/records', {
      params: {
        page: records.page,
        pageSize: records.pageSize,
        decision: filters.decision,
        targetType: filters.targetType
      }
    })
    records.list = data?.list ?? []
    records.total = data?.total ?? 0
    records.totalPages = Math.max(1, data?.totalPages ?? 1)
  } catch (error) {
    setNotice(error.message || '审核记录加载失败')
  }
}

const loadWords = async () => {
  try {
    const data = await api('/admin/moderation/sensitive-words', {
      params: { page: words.page, pageSize: words.pageSize, keyword: filters.keyword }
    })
    words.list = data?.list ?? []
    words.total = data?.total ?? 0
    words.totalPages = Math.max(1, data?.totalPages ?? 1)
  } catch (error) {
    setNotice(error.message || '关键词库加载失败')
  }
}

const loadReports = async () => {
  try {
    const data = await api('/admin/reports', {
      params: { page: reports.page, pageSize: reports.pageSize, status: filters.reportStatus }
    })
    reports.list = data?.list ?? []
    reports.total = data?.total ?? 0
    reports.totalPages = Math.max(1, data?.totalPages ?? 1)
  } catch (error) {
    setNotice(error.message || '举报列表加载失败')
  }
}

const refreshAll = async () => {
  await Promise.all([loadSummary(), loadRecords(), loadWords(), loadReports()])
}

onMounted(refreshAll)

const decisionText = (value) => DECISION_LABELS[value] || value || '-'
const targetText = (value) => TARGET_LABELS[value] || value || '-'
const statusText = (value) => REPORT_STATUS_LABELS[value] || value || '-'
const reasonText = (value) => REASON_LABELS[value] || value || '-'

const matchText = (value) => {
  if (!value) return '-'
  let items = value
  if (typeof value === 'string') {
    try {
      items = JSON.parse(value)
    } catch {
      return value
    }
  }
  if (!Array.isArray(items) || items.length === 0) return '无命中'
  return items.map((item) => `${item.word}（${item.level}）`).join('、')
}

const addWord = async () => {
  if (!wordForm.word.trim()) {
    setNotice('请输入关键词')
    return
  }
  busy.value = true
  try {
    await api('/admin/moderation/sensitive-words', {
      method: 'POST',
      body: {
        word: wordForm.word.trim(),
        category: wordForm.category.trim() || 'other',
        level: wordForm.level
      }
    })
    wordForm.word = ''
    setNotice('关键词已添加')
    await refreshAll()
  } catch (error) {
    setNotice(error.message || '添加失败')
  } finally {
    busy.value = false
  }
}

const toggleWord = async (row) => {
  try {
    await api(`/admin/moderation/sensitive-words/${row.id}`, {
      method: 'PATCH',
      body: { enabled: !row.enabled }
    })
    await refreshAll()
  } catch (error) {
    setNotice(error.message || '操作失败')
  }
}

const removeWord = async (row) => {
  const ok = await confirmDialog({ title: '删除关键词', message: `确认删除关键词「${row.word}」？` })
  if (!ok) return
  try {
    await api(`/admin/moderation/sensitive-words/${row.id}`, { method: 'DELETE' })
    setNotice('关键词已删除')
    await refreshAll()
  } catch (error) {
    setNotice(error.message || '删除失败')
  }
}

const runProbe = async () => {
  if (!probeText.value.trim()) {
    setNotice('请输入待检测文本')
    return
  }
  busy.value = true
  try {
    probeResult.value = await api('/admin/moderation/check', {
      method: 'POST',
      body: { text: probeText.value }
    })
    await refreshAll()
  } catch (error) {
    setNotice(error.message || '检测失败')
  } finally {
    busy.value = false
  }
}

const openHandle = (row) => {
  handleDraft.id = row.id
  handleDraft.action = 'accept'
  handleDraft.note = ''
}

const closeHandle = () => {
  handleDraft.id = null
}

const submitHandle = async () => {
  if (!handleDraft.note.trim()) {
    setNotice('请填写复核结论')
    return
  }
  busy.value = true
  try {
    await api(`/admin/reports/${handleDraft.id}/handle`, {
      method: 'POST',
      body: { action: handleDraft.action, note: handleDraft.note.trim() }
    })
    setNotice('复核完成')
    closeHandle()
    await refreshAll()
  } catch (error) {
    setNotice(error.message || '复核失败')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="governance-page">
    <header class="page-header">
      <div>
        <h1>内容生态治理</h1>
        <p class="subtitle">
          算法备案取证：关键词自动过滤、审核留痕、举报入口与人工复核
        </p>
      </div>
      <button
        type="button"
        class="btn btn-ghost"
        @click="refreshAll"
      >
        刷新数据
      </button>
    </header>

    <p
      v-if="message"
      class="notice"
      role="status"
    >
      {{ message }}
    </p>

    <section class="summary-grid">
      <div
        v-for="card in summaryCards"
        :key="card.label"
        class="summary-card"
        :class="`tone-${card.tone}`"
      >
        <span class="summary-label">{{ card.label }}</span>
        <strong class="summary-value">{{ card.value }}</strong>
      </div>
    </section>

    <nav class="tabs" aria-label="治理模块">
      <button
        v-for="tab in [
          { key: 'records', label: '自动审核记录' },
          { key: 'words', label: '关键词过滤' },
          { key: 'reports', label: '举报与人工复核' }
        ]"
        :key="tab.key"
        type="button"
        class="tab"
        :class="{ active: activeTab === tab.key }"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </nav>

    <section
      v-if="activeTab === 'records'"
      class="panel"
      data-testid="moderation-records"
    >
      <div class="filter-row">
        <label>
          处置结果
          <select v-model="filters.decision" @change="records.page = 1; loadRecords()">
            <option value="">全部</option>
            <option value="PASS">放行</option>
            <option value="REVIEW">转人工</option>
            <option value="BLOCK">拦截</option>
          </select>
        </label>
        <label>
          内容类型
          <select v-model="filters.targetType" @change="records.page = 1; loadRecords()">
            <option value="">全部</option>
            <option value="achievement">成果</option>
            <option value="demand">需求</option>
            <option value="manual_probe">审核自测</option>
          </select>
        </label>
        <span class="filter-total">共 {{ records.total }} 条记录</span>
      </div>

      <div class="table-wrap">
        <SmartTable>
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>内容对象</th>
              <th>触发来源</th>
              <th>处置结果</th>
              <th>命中关键词</th>
              <th>耗时</th>
              <th>Request ID</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in records.list" :key="row.id">
              <td>{{ fmtTime(row.createdAt) }}</td>
              <td>{{ targetText(row.targetType) }} #{{ row.targetId || '-' }}</td>
              <td>{{ row.source }}</td>
              <td>
                <span class="badge" :class="`decision-${row.decision}`">
                  {{ decisionText(row.decision) }}
                </span>
              </td>
              <td>{{ matchText(row.matchedWords) }}</td>
              <td>{{ row.latencyMs }} ms</td>
              <td class="mono">{{ row.requestId || '-' }}</td>
            </tr>
            <tr v-if="records.list.length === 0">
              <td colspan="7" class="empty">暂无审核记录</td>
            </tr>
          </tbody>
        </table>
        </SmartTable>
      </div>
    </section>

    <section
      v-if="activeTab === 'words'"
      class="panel"
      data-testid="sensitive-words"
    >
      <div class="inline-form">
        <label>
          关键词
          <input v-model="wordForm.word" maxlength="128" placeholder="输入要拦截或转人工的词" />
        </label>
        <label>
          分类
          <select v-model="wordForm.category">
            <option value="other">其他</option>
            <option value="illegal">违法违规</option>
            <option value="fraud">诈骗欺诈</option>
            <option value="misleading">虚假误导</option>
          </select>
        </label>
        <label>
          处置级别
          <select v-model="wordForm.level">
            <option value="BLOCK">拦截</option>
            <option value="REVIEW">转人工</option>
          </select>
        </label>
        <button type="button" class="btn btn-primary" :disabled="busy" @click="addWord">
          添加关键词
        </button>
      </div>

      <div class="filter-row">
        <label>
          搜索关键词
          <input v-model="filters.keyword" placeholder="按词条筛选" @keyup.enter="words.page = 1; loadWords()" />
        </label>
        <button type="button" class="btn btn-ghost" @click="words.page = 1; loadWords()">查询</button>
        <span class="filter-total">共 {{ words.total }} 条规则</span>
      </div>

      <div class="table-wrap">
        <SmartTable>
        <table>
          <thead>
            <tr>
              <th>关键词</th>
              <th>分类</th>
              <th>处置级别</th>
              <th>状态</th>
              <th>更新时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in words.list" :key="row.id">
              <td class="strong">{{ row.word }}</td>
              <td>{{ row.category }}</td>
              <td>{{ row.level === 'BLOCK' ? '拦截' : '转人工' }}</td>
              <td>{{ row.enabled ? '生效' : '停用' }}</td>
              <td>{{ fmtTime(row.updatedAt) }}</td>
              <td class="actions">
                <button type="button" class="link" @click="toggleWord(row)">
                  {{ row.enabled ? '停用' : '启用' }}
                </button>
                <button type="button" class="link danger" @click="removeWord(row)">删除</button>
              </td>
            </tr>
            <tr v-if="words.list.length === 0">
              <td colspan="6" class="empty">暂无关键词</td>
            </tr>
          </tbody>
        </table>
        </SmartTable>
      </div>

      <div class="probe-box">
        <h2>过滤效果自测</h2>
        <p>输入文本后即时执行关键词匹配，结果会写入自动审核记录。</p>
        <div class="probe-input">
          <input
            v-model="probeText"
            maxlength="4000"
            placeholder="例如：这是一条包含赌博信息的描述"
            @keyup.enter="runProbe"
          />
          <button type="button" class="btn btn-primary" :disabled="busy" @click="runProbe">
            立即检测
          </button>
        </div>
        <div v-if="probeResult" class="probe-result">
          <span>检测结果：</span>
          <strong class="badge" :class="`decision-${probeResult.decision}`">
            {{ decisionText(probeResult.decision) }}
          </strong>
          <span>命中：{{ matchText(probeResult.matchedWords) }}</span>
        </div>
      </div>
    </section>

    <section
      v-if="activeTab === 'reports'"
      class="panel"
      data-testid="content-reports"
    >
      <div class="filter-row">
        <label>
          复核状态
          <select v-model="filters.reportStatus" @change="reports.page = 1; loadReports()">
            <option value="">全部</option>
            <option value="PENDING">待复核</option>
            <option value="ACCEPTED">举报成立</option>
            <option value="REJECTED">举报不成立</option>
          </select>
        </label>
        <span class="filter-total">共 {{ reports.total }} 条举报</span>
      </div>

      <div class="table-wrap">
        <SmartTable>
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>举报对象</th>
              <th>原因</th>
              <th>举报说明</th>
              <th>状态</th>
              <th>复核结论 / 操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in reports.list" :key="row.id">
              <td>{{ fmtTime(row.createdAt) }}</td>
              <td>{{ targetText(row.targetType) }} #{{ row.targetId }}</td>
              <td>{{ reasonText(row.reason) }}</td>
              <td class="detail-cell">{{ row.detail }}</td>
              <td>
                <span class="badge" :class="`status-${row.status}`">{{ statusText(row.status) }}</span>
              </td>
              <td>
                <div v-if="handleDraft.id === row.id" class="handle-form">
                  <select v-model="handleDraft.action">
                    <option value="accept">举报成立</option>
                    <option value="reject">举报不成立</option>
                  </select>
                  <input v-model="handleDraft.note" maxlength="1000" placeholder="填写人工复核结论" />
                  <button type="button" class="btn btn-primary" :disabled="busy" @click="submitHandle">
                    提交
                  </button>
                  <button type="button" class="btn btn-ghost" @click="closeHandle">取消</button>
                </div>
                <button
                  v-else-if="row.status === 'PENDING'"
                  type="button"
                  class="link"
                  @click="openHandle(row)"
                >
                  人工复核
                </button>
                <span v-else>{{ row.handleNote || '-' }}</span>
              </td>
            </tr>
            <tr v-if="reports.list.length === 0">
              <td colspan="6" class="empty">暂无举报记录</td>
            </tr>
          </tbody>
        </table>
        </SmartTable>
      </div>
    </section>
  </div>
</template>

<style scoped>
.governance-page {
  padding: 24px;
  color: #1f2d3d;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

h1 {
  margin: 0 0 6px;
  font-size: 22px;
}

.subtitle {
  margin: 0;
  color: #7b8795;
  font-size: 13px;
}

.notice {
  padding: 10px 14px;
  border-radius: 8px;
  background: #eef5ff;
  color: #2b5ea8;
  font-size: 13px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.summary-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px 18px;
  border: 1px solid #e8edf4;
  border-radius: 11px;
  background: #fff;
  box-shadow: 0 2px 12px rgba(40, 72, 110, 0.05);
}

.summary-label {
  color: #7b8795;
  font-size: 12px;
}

.summary-value {
  font-size: 24px;
}

.tone-pass .summary-value { color: #1a9b62; }
.tone-review .summary-value { color: #d98b13; }
.tone-block .summary-value { color: #d64545; }

.tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 14px;
}

.tab {
  padding: 9px 16px;
  border: 1px solid #e8edf4;
  border-radius: 8px;
  background: #fff;
  color: #46576b;
  cursor: pointer;
  font-size: 13px;
}

.tab.active {
  border-color: #2b6cb0;
  background: #edf4ff;
  color: #2b6cb0;
  font-weight: 600;
}

.panel {
  padding: 18px;
  border: 1px solid #e8edf4;
  border-radius: 11px;
  background: #fff;
  box-shadow: 0 2px 12px rgba(40, 72, 110, 0.05);
}

.filter-row,
.inline-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  margin-bottom: 16px;
}

label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  color: #6b7888;
  font-size: 12px;
}

input,
select {
  min-width: 160px;
  padding: 8px 10px;
  border: 1px solid #dce3ec;
  border-radius: 7px;
  color: #1f2d3d;
  font-size: 13px;
}

.btn {
  padding: 8px 14px;
  border-radius: 7px;
  cursor: pointer;
  font-size: 13px;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-primary {
  border: 1px solid #2b6cb0;
  background: #2b6cb0;
  color: #fff;
}

.btn-ghost {
  border: 1px solid #dce3ec;
  background: #fff;
  color: #46576b;
}

.filter-total {
  align-self: center;
  color: #8b97a5;
  font-size: 12px;
}

.table-wrap {
  overflow-x: auto;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

th,
td {
  padding: 10px 12px;
  border-bottom: 1px solid #edf1f6;
  text-align: left;
  vertical-align: top;
}

th {
  background: #f8fafd;
  color: #637287;
  font-weight: 600;
}

.strong {
  font-weight: 600;
}

.mono {
  font-family: monospace;
  font-size: 11px;
}

.detail-cell {
  max-width: 280px;
  word-break: break-all;
}

.empty {
  padding: 28px;
  color: #9aa6b4;
  text-align: center;
}

.badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 12px;
  font-size: 12px;
  white-space: nowrap;
}

.decision-PASS { background: #e7f6ee; color: #1a7a4d; }
.decision-REVIEW { background: #fff4e2; color: #a86a0d; }
.decision-BLOCK { background: #fdeaea; color: #b53232; }
.status-PENDING { background: #fff4e2; color: #a86a0d; }
.status-ACCEPTED { background: #fdeaea; color: #b53232; }
.status-REJECTED { background: #eef1f5; color: #637287; }

.actions {
  display: flex;
  gap: 12px;
}

.link {
  padding: 0;
  border: 0;
  background: none;
  color: #2b6cb0;
  cursor: pointer;
  font-size: 13px;
}

.link.danger {
  color: #c53030;
}

.handle-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.handle-form input {
  min-width: 200px;
}

.probe-box {
  margin-top: 20px;
  padding: 16px;
  border: 1px dashed #cdd9e8;
  border-radius: 9px;
  background: #fafcff;
}

.probe-box h2 {
  margin: 0 0 6px;
  font-size: 15px;
}

.probe-box p {
  margin: 0 0 12px;
  color: #7b8795;
  font-size: 12px;
}

.probe-input {
  display: flex;
  gap: 10px;
}

.probe-input input {
  flex: 1;
}

.probe-result {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
  font-size: 13px;
}
</style>
