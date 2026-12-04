<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../../api/client'

const activeTab = ref('overview')
const loading = ref(false)
const errorMsg = ref('')
const noticeMsg = ref('')

// Tab 1: 漏斗 + 逾期线索 + 提醒偏好
const funnel = ref(null)
const overdueLeads = ref([])
const prefForm = reactive({
  allowMatchAlerts: true,
  allowFollowupReminders: true,
  dailyCap: 10,
  quietHoursStart: '',
  quietHoursEnd: '',
})

// Tab 2: 双向匹配任务
const matchTasks = ref([])
const matchFilterStatus = ref('')
const newMatchForm = reactive({
  sourceType: 'achievement',
  sourceId: '',
  idempotencyKey: '',
})
const selectedTask = ref(null)

// Tab 3: 线索管理
const leads = ref([])
const leadFilterStage = ref('')
const newLeadForm = reactive({
  sourceType: 'manual',
  achievementId: '',
  demandId: '',
  priority: 'normal',
  summary: '',
})
const activeLead = ref(null)
const leadFollowups = ref([])
const transitionForm = reactive({
  toStage: 'contacted',
  note: '',
})
const assignManagerUserId = ref('')
const convertTitle = ref('')

// Tab 4: 转化项目与里程碑
const projects = ref([])
const projectFilterStatus = ref('')
const newProjectForm = reactive({
  title: '',
  leadId: '',
  achievementId: '',
  demandId: '',
  contractAmountWan: '',
})
const activeProject = ref(null)
const projectMilestones = ref([])
const projectStatusTarget = ref('diligence')
const newMilestoneForm = reactive({
  title: '',
  deliverableSummary: '',
})

const STAGE_LABELS = {
  new: '新线索',
  contacted: '已联系',
  evaluating: '评估中',
  negotiating: '商务洽谈',
  project_converted: '已转项目',
  closed_won: '已成单',
  closed_lost: '已流失',
}

const PROJECT_STATUS_LABELS = {
  initiated: '已立项',
  diligence: '尽调评估',
  contracting: '签约中',
  executing: '履约执行',
  completed: '已完成',
  terminated: '已终止',
}

function clearMessages() {
  errorMsg.value = ''
  noticeMsg.value = ''
}

async function loadOverview() {
  clearMessages()
  loading.value = true
  try {
    const [funnelRes, overdueRes, prefRes] = await Promise.all([
      api('/admin/transfer-ops/funnel'),
      api('/admin/transfer-ops/leads/overdue'),
      api('/admin/transfer-ops/notification-preferences'),
    ])
    funnel.value = funnelRes || null
    overdueLeads.value = overdueRes?.list || []
    if (prefRes) {
      prefForm.allowMatchAlerts = Boolean(prefRes.allowMatchAlerts)
      prefForm.allowFollowupReminders = Boolean(prefRes.allowFollowupReminders)
      prefForm.dailyCap = prefRes.dailyCap ?? 10
      prefForm.quietHoursStart = prefRes.quietHoursStart ?? ''
      prefForm.quietHoursEnd = prefRes.quietHoursEnd ?? ''
    }
  } catch (err) {
    errorMsg.value = err?.message || '加载转化总览失败'
  } finally {
    loading.value = false
  }
}

async function savePreferences() {
  clearMessages()
  loading.value = true
  try {
    await api('/admin/transfer-ops/notification-preferences', {
      method: 'PUT',
      body: {
        allowMatchAlerts: prefForm.allowMatchAlerts,
        allowFollowupReminders: prefForm.allowFollowupReminders,
        dailyCap: Number(prefForm.dailyCap || 10),
        quietHoursStart: prefForm.quietHoursStart === '' ? null : Number(prefForm.quietHoursStart),
        quietHoursEnd: prefForm.quietHoursEnd === '' ? null : Number(prefForm.quietHoursEnd),
      },
    })
    noticeMsg.value = '提醒偏好已保存'
  } catch (err) {
    errorMsg.value = err?.message || '保存提醒偏好失败'
  } finally {
    loading.value = false
  }
}

async function loadMatchTasks() {
  clearMessages()
  loading.value = true
  try {
    const res = await api('/admin/transfer-ops/matches/tasks', {
      params: matchFilterStatus.value ? { status: matchFilterStatus.value } : undefined,
    })
    matchTasks.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '加载匹配任务失败'
  } finally {
    loading.value = false
  }
}

async function createMatchTask() {
  clearMessages()
  if (!newMatchForm.sourceId) {
    errorMsg.value = '请输入成果或需求 ID'
    return
  }
  loading.value = true
  try {
    const key = newMatchForm.idempotencyKey.trim() || `wb-${newMatchForm.sourceType}-${newMatchForm.sourceId}-${Date.now()}`
    await api('/admin/transfer-ops/matches/tasks', {
      method: 'POST',
      body: {
        sourceType: newMatchForm.sourceType,
        sourceId: Number(newMatchForm.sourceId),
        idempotencyKey: key,
      },
    })
    newMatchForm.idempotencyKey = ''
    noticeMsg.value = '双向匹配任务已提交'
    await loadMatchTasks()
  } catch (err) {
    errorMsg.value = err?.message || '创建匹配任务失败'
  } finally {
    loading.value = false
  }
}

async function retryMatchTask(taskId) {
  clearMessages()
  try {
    await api(`/admin/transfer-ops/matches/tasks/${taskId}/retry`, { method: 'POST' })
    noticeMsg.value = `任务 #${taskId} 已重新入队`
    await loadMatchTasks()
  } catch (err) {
    errorMsg.value = err?.message || '重试任务失败'
  }
}

async function cancelMatchTask(taskId) {
  clearMessages()
  try {
    await api(`/admin/transfer-ops/matches/tasks/${taskId}/cancel`, { method: 'POST' })
    noticeMsg.value = `任务 #${taskId} 已取消`
    await loadMatchTasks()
  } catch (err) {
    errorMsg.value = err?.message || '取消任务失败'
  }
}

async function createLeadFromMatch(task, item) {
  clearMessages()
  try {
    const isAchSrc = task.sourceType === 'achievement'
    await api('/admin/transfer-ops/leads', {
      method: 'POST',
      body: {
        sourceType: 'bidirectional_match',
        sourceId: task.id,
        achievementId: isAchSrc ? task.sourceId : item.targetId,
        demandId: isAchSrc ? item.targetId : task.sourceId,
        priority: 'high',
        summary: `双向匹配转化：${item.title || `${item.targetType}#${item.targetId}`}（匹配分 ${item.score}）`,
      },
    })
    noticeMsg.value = '已根据匹配结果生成转化线索'
    activeTab.value = 'leads'
    await loadLeads()
  } catch (err) {
    errorMsg.value = err?.message || '生成线索失败'
  }
}

async function loadLeads() {
  clearMessages()
  loading.value = true
  try {
    const res = await api('/admin/transfer-ops/leads', {
      params: leadFilterStage.value ? { stage: leadFilterStage.value } : undefined,
    })
    leads.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '加载线索列表失败'
  } finally {
    loading.value = false
  }
}

async function createLead() {
  clearMessages()
  if (!newLeadForm.summary.trim()) {
    errorMsg.value = '请填写线索摘要'
    return
  }
  loading.value = true
  try {
    await api('/admin/transfer-ops/leads', {
      method: 'POST',
      body: {
        sourceType: newLeadForm.sourceType,
        achievementId: newLeadForm.achievementId ? Number(newLeadForm.achievementId) : null,
        demandId: newLeadForm.demandId ? Number(newLeadForm.demandId) : null,
        priority: newLeadForm.priority,
        summary: newLeadForm.summary.trim(),
      },
    })
    newLeadForm.summary = ''
    noticeMsg.value = '转化线索已创建'
    await loadLeads()
  } catch (err) {
    errorMsg.value = err?.message || '创建线索失败'
  } finally {
    loading.value = false
  }
}

async function selectLead(lead) {
  activeLead.value = lead
  convertTitle.value = lead.summary || `线索 #${lead.id} 转化项目`
  assignManagerUserId.value = lead.managerUserId ? String(lead.managerUserId) : ''
  try {
    const res = await api(`/admin/transfer-ops/leads/${lead.id}/followups`)
    leadFollowups.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '加载跟进记录失败'
  }
}

async function submitLeadTransition() {
  if (!activeLead.value) return
  clearMessages()
  try {
    const updated = await api(`/admin/transfer-ops/leads/${activeLead.value.id}/transition`, {
      method: 'POST',
      body: {
        toStage: transitionForm.toStage,
        note: transitionForm.note.trim(),
        version: activeLead.value.version,
      },
    })
    transitionForm.note = ''
    activeLead.value = updated
    noticeMsg.value = '线索阶段已更新'
    await loadLeads()
    await selectLead(updated)
  } catch (err) {
    errorMsg.value = err?.message || '线索阶段流转失败'
  }
}

async function submitAssignLead() {
  if (!activeLead.value || !assignManagerUserId.value) return
  clearMessages()
  try {
    const updated = await api(`/admin/transfer-ops/leads/${activeLead.value.id}/assign`, {
      method: 'POST',
      body: { managerUserId: Number(assignManagerUserId.value) },
    })
    activeLead.value = updated
    noticeMsg.value = '线索负责人已更新'
    await loadLeads()
    await selectLead(updated)
  } catch (err) {
    errorMsg.value = err?.message || '指派负责人失败'
  }
}

async function submitConvertLead() {
  if (!activeLead.value) return
  clearMessages()
  try {
    await api(`/admin/transfer-ops/leads/${activeLead.value.id}/convert-project`, {
      method: 'POST',
      body: { title: convertTitle.value.trim() || undefined },
    })
    noticeMsg.value = '线索已转为转化项目'
    activeTab.value = 'projects'
    await loadProjects()
  } catch (err) {
    errorMsg.value = err?.message || '转化立项失败'
  }
}

async function loadProjects() {
  clearMessages()
  loading.value = true
  try {
    const res = await api('/admin/transfer-ops/projects', {
      params: projectFilterStatus.value ? { status: projectFilterStatus.value } : undefined,
    })
    projects.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '加载转化项目失败'
  } finally {
    loading.value = false
  }
}

async function createProject() {
  clearMessages()
  if (!newProjectForm.title.trim()) {
    errorMsg.value = '请输入项目名称'
    return
  }
  loading.value = true
  try {
    await api('/admin/transfer-ops/projects', {
      method: 'POST',
      body: {
        title: newProjectForm.title.trim(),
        leadId: newProjectForm.leadId ? Number(newProjectForm.leadId) : null,
        achievementId: newProjectForm.achievementId ? Number(newProjectForm.achievementId) : null,
        demandId: newProjectForm.demandId ? Number(newProjectForm.demandId) : null,
        contractAmountWan: newProjectForm.contractAmountWan ? Number(newProjectForm.contractAmountWan) : null,
      },
    })
    newProjectForm.title = ''
    noticeMsg.value = '转化项目已创建'
    await loadProjects()
  } catch (err) {
    errorMsg.value = err?.message || '创建项目失败'
  } finally {
    loading.value = false
  }
}

async function selectProject(proj) {
  activeProject.value = proj
  try {
    const res = await api(`/admin/transfer-ops/projects/${proj.id}/milestones`)
    projectMilestones.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '加载里程碑失败'
  }
}

async function submitProjectStatus() {
  if (!activeProject.value) return
  clearMessages()
  try {
    const updated = await api(`/admin/transfer-ops/projects/${activeProject.value.id}/status`, {
      method: 'POST',
      body: { status: projectStatusTarget.value },
    })
    activeProject.value = updated
    noticeMsg.value = '项目状态已更新'
    await loadProjects()
  } catch (err) {
    errorMsg.value = err?.message || '更新项目状态失败'
  }
}

async function addMilestone() {
  if (!activeProject.value || !newMilestoneForm.title.trim()) return
  clearMessages()
  try {
    await api(`/admin/transfer-ops/projects/${activeProject.value.id}/milestones`, {
      method: 'POST',
      body: {
        title: newMilestoneForm.title.trim(),
        deliverableSummary: newMilestoneForm.deliverableSummary.trim(),
      },
    })
    newMilestoneForm.title = ''
    newMilestoneForm.deliverableSummary = ''
    noticeMsg.value = '里程碑已添加'
    await selectProject(activeProject.value)
  } catch (err) {
    errorMsg.value = err?.message || '添加里程碑失败'
  }
}

async function updateMilestoneStatus(msId, status) {
  clearMessages()
  try {
    await api(`/admin/transfer-ops/milestones/${msId}`, {
      method: 'PATCH',
      body: { status },
    })
    noticeMsg.value = '里程碑状态已更新'
    if (activeProject.value) await selectProject(activeProject.value)
  } catch (err) {
    errorMsg.value = err?.message || '更新里程碑失败'
  }
}

async function deleteMilestone(msId) {
  clearMessages()
  try {
    await api(`/admin/transfer-ops/milestones/${msId}`, { method: 'DELETE' })
    noticeMsg.value = '里程碑已删除'
    if (activeProject.value) await selectProject(activeProject.value)
  } catch (err) {
    errorMsg.value = err?.message || '删除里程碑失败'
  }
}

function switchTab(tab) {
  activeTab.value = tab
  if (tab === 'overview') loadOverview()
  else if (tab === 'matches') loadMatchTasks()
  else if (tab === 'leads') loadLeads()
  else if (tab === 'projects') loadProjects()
}

onMounted(() => {
  loadOverview()
})
</script>

<template>
  <div class="wb-page">
    <header class="wb-header">
      <div>
        <h2>技术经理人工作台</h2>
        <p class="wb-subtitle">智能双向匹配 · 线索跟进转化 · 项目里程碑 · 全链路漏斗</p>
      </div>
      <div class="wb-tabs">
        <button type="button" :class="{ active: activeTab === 'overview' }" @click="switchTab('overview')">转化总览与漏斗</button>
        <button type="button" :class="{ active: activeTab === 'matches' }" @click="switchTab('matches')">智能双向匹配</button>
        <button type="button" :class="{ active: activeTab === 'leads' }" @click="switchTab('leads')">线索管理</button>
        <button type="button" :class="{ active: activeTab === 'projects' }" @click="switchTab('projects')">转化项目与里程碑</button>
      </div>
    </header>

    <p v-if="errorMsg" class="wb-alert error">{{ errorMsg }}</p>
    <p v-if="noticeMsg" class="wb-alert success">{{ noticeMsg }}</p>

    <!-- Tab 1: 总览与漏斗 -->
    <section v-if="activeTab === 'overview'" class="wb-grid">
      <div class="wb-card">
        <div class="wb-card-head">
          <h3>全链路转化漏斗</h3>
          <button type="button" :disabled="loading" @click="loadOverview">刷新</button>
        </div>
        <div v-if="funnel" class="wb-funnel">
          <div v-for="stage in funnel.stages" :key="stage" class="wb-funnel-item">
            <span class="wb-stage-name">{{ stage }}</span>
            <strong>{{ funnel.total?.[stage] ?? 0 }}</strong>
            <small>AI {{ funnel.aiAttributed?.[stage] ?? 0 }} / 自然 {{ funnel.organic?.[stage] ?? 0 }}</small>
          </div>
          <div class="wb-rates">
            <span>曝光→线索转化率：{{ ((funnel.rates?.exposureToLeadRate || 0) * 100).toFixed(2) }}%</span>
            <span>线索→成单率：{{ ((funnel.rates?.leadToWonRate || 0) * 100).toFixed(2) }}%</span>
            <span>AI 线索占比：{{ ((funnel.rates?.aiShareOfLeads || 0) * 100).toFixed(2) }}%</span>
          </div>
        </div>
      </div>

      <div class="wb-card">
        <h3>逾期跟进线索（{{ overdueLeads.length }}）</h3>
        <ul v-if="overdueLeads.length" class="wb-list">
          <li v-for="l in overdueLeads" :key="l.id">
            <span>#{{ l.id }} {{ l.summary }}</span>
            <small>{{ STAGE_LABELS[l.stage] || l.stage }} · 逾期 {{ l.nextFollowupAt }}</small>
          </li>
        </ul>
        <p v-else class="wb-empty">暂无逾期未跟进线索</p>
      </div>

      <div class="wb-card">
        <h3>智能提醒门控偏好</h3>
        <div class="wb-form-row">
          <label><input v-model="prefForm.allowMatchAlerts" type="checkbox" /> 接收双向匹配完成提醒</label>
          <label><input v-model="prefForm.allowFollowupReminders" type="checkbox" /> 接收线索/项目跟进提醒</label>
        </div>
        <div class="wb-form-row">
          <label>每日上限 <input v-model.number="prefForm.dailyCap" type="number" min="0" max="200" /></label>
          <label>勿扰开始(0-23) <input v-model="prefForm.quietHoursStart" type="number" min="0" max="23" placeholder="可选" /></label>
          <label>勿扰结束(0-23) <input v-model="prefForm.quietHoursEnd" type="number" min="0" max="23" placeholder="可选" /></label>
          <button type="button" :disabled="loading" @click="savePreferences">保存偏好</button>
        </div>
      </div>
    </section>

    <!-- Tab 2: 智能双向匹配 -->
    <section v-if="activeTab === 'matches'" class="wb-stack">
      <div class="wb-card">
        <h3>发起双向匹配任务</h3>
        <div class="wb-form-row">
          <select v-model="newMatchForm.sourceType">
            <option value="achievement">成果找需求</option>
            <option value="demand">需求找成果</option>
          </select>
          <input v-model="newMatchForm.sourceId" type="number" min="1" placeholder="成果或需求 ID" />
          <input v-model="newMatchForm.idempotencyKey" placeholder="幂等键（可选）" />
          <button type="button" :disabled="loading" @click="createMatchTask">提交匹配任务</button>
          <select v-model="matchFilterStatus" @change="loadMatchTasks">
            <option value="">全部状态</option>
            <option value="queued">queued</option>
            <option value="running">running</option>
            <option value="completed">completed</option>
            <option value="failed">failed</option>
            <option value="cancelled">cancelled</option>
          </select>
          <button type="button" @click="loadMatchTasks">刷新</button>
        </div>
      </div>

      <div class="wb-card">
        <table class="wb-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>来源</th>
              <th>状态</th>
              <th>命中数</th>
              <th>尝试次数</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in matchTasks" :key="t.id">
              <td>#{{ t.id }}</td>
              <td>{{ t.sourceType }}#{{ t.sourceId }}</td>
              <td>{{ t.status }}</td>
              <td>{{ t.matchedCount }}</td>
              <td>{{ t.attempts }}/{{ t.maxAttempts }}</td>
              <td class="wb-actions">
                <button type="button" @click="selectedTask = t">查看结果</button>
                <button v-if="t.status === 'failed' || t.status === 'cancelled'" type="button" @click="retryMatchTask(t.id)">重试</button>
                <button v-if="t.status === 'queued' || t.status === 'running'" type="button" @click="cancelMatchTask(t.id)">取消</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="selectedTask" class="wb-card">
        <h3>匹配任务 #{{ selectedTask.id }} 结果明细</h3>
        <ul v-if="selectedTask.results?.length" class="wb-list">
          <li v-for="item in selectedTask.results" :key="`${item.targetType}-${item.targetId}`">
            <span>{{ item.targetType }}#{{ item.targetId }} · {{ item.title }}（相似度 {{ item.score }}，词元：{{ (item.matchedTerms || []).join(' / ') }}）</span>
            <button type="button" @click="createLeadFromMatch(selectedTask, item)">转为线索</button>
          </li>
        </ul>
        <p v-else class="wb-empty">暂无匹配候选结果（任务状态：{{ selectedTask.status }}）</p>
      </div>
    </section>

    <!-- Tab 3: 线索管理 -->
    <section v-if="activeTab === 'leads'" class="wb-stack">
      <div class="wb-card">
        <h3>新建转化线索</h3>
        <div class="wb-form-row">
          <select v-model="newLeadForm.priority">
            <option value="low">low</option>
            <option value="normal">normal</option>
            <option value="high">high</option>
            <option value="urgent">urgent</option>
          </select>
          <input v-model="newLeadForm.achievementId" type="number" min="1" placeholder="关联成果 ID（可选）" />
          <input v-model="newLeadForm.demandId" type="number" min="1" placeholder="关联需求 ID（可选）" />
          <input v-model="newLeadForm.summary" placeholder="线索摘要" />
          <button type="button" :disabled="loading" @click="createLead">创建线索</button>
          <select v-model="leadFilterStage" @change="loadLeads">
            <option value="">全部阶段</option>
            <option v-for="(label, code) in STAGE_LABELS" :key="code" :value="code">{{ label }}</option>
          </select>
        </div>
      </div>

      <div class="wb-card">
        <table class="wb-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>摘要</th>
              <th>阶段</th>
              <th>优先级</th>
              <th>负责人</th>
              <th>版本</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="l in leads" :key="l.id">
              <td>#{{ l.id }}</td>
              <td>{{ l.summary }}</td>
              <td>{{ STAGE_LABELS[l.stage] || l.stage }}</td>
              <td>{{ l.priority }}</td>
              <td>{{ l.managerUserId || '-' }}</td>
              <td>v{{ l.version }}</td>
              <td><button type="button" @click="selectLead(l)">跟进与转化</button></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="activeLead" class="wb-card">
        <h3>线索 #{{ activeLead.id }} 操作面板（当前：{{ STAGE_LABELS[activeLead.stage] || activeLead.stage }}）</h3>
        <div class="wb-form-row">
          <select v-model="transitionForm.toStage">
            <option v-for="(label, code) in STAGE_LABELS" :key="code" :value="code">{{ label }}</option>
          </select>
          <input v-model="transitionForm.note" placeholder="填写跟进记录（必填）" />
          <button type="button" @click="submitLeadTransition">推进阶段</button>
        </div>
        <div class="wb-form-row">
          <input v-model="assignManagerUserId" type="number" min="1" placeholder="指派技术经理人用户 ID" />
          <button type="button" @click="submitAssignLead">指派负责人</button>
          <input v-model="convertTitle" placeholder="立项项目标题" />
          <button type="button" @click="submitConvertLead">转为转化项目</button>
        </div>
        <ul v-if="leadFollowups.length" class="wb-list">
          <li v-for="f in leadFollowups" :key="f.id">
            <span>{{ f.fromStage }} → {{ f.toStage }}：{{ f.note }}</span>
            <small>{{ f.createdAt }}</small>
          </li>
        </ul>
      </div>
    </section>

    <!-- Tab 4: 转化项目与里程碑 -->
    <section v-if="activeTab === 'projects'" class="wb-stack">
      <div class="wb-card">
        <h3>新建转化项目</h3>
        <div class="wb-form-row">
          <input v-model="newProjectForm.title" placeholder="项目名称" />
          <input v-model="newProjectForm.leadId" type="number" min="1" placeholder="来源线索 ID（可选）" />
          <input v-model="newProjectForm.contractAmountWan" type="number" step="0.01" placeholder="合同金额（万元）" />
          <button type="button" :disabled="loading" @click="createProject">创建项目</button>
          <select v-model="projectFilterStatus" @change="loadProjects">
            <option value="">全部状态</option>
            <option v-for="(label, code) in PROJECT_STATUS_LABELS" :key="code" :value="code">{{ label }}</option>
          </select>
        </div>
      </div>

      <div class="wb-card">
        <table class="wb-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>项目名称</th>
              <th>状态</th>
              <th>合同额(万)</th>
              <th>负责人</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in projects" :key="p.id">
              <td>#{{ p.id }}</td>
              <td>{{ p.title }}</td>
              <td>{{ PROJECT_STATUS_LABELS[p.status] || p.status }}</td>
              <td>{{ p.contractAmountWan ?? '-' }}</td>
              <td>{{ p.managerUserId || '-' }}</td>
              <td><button type="button" @click="selectProject(p)">管理里程碑</button></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="activeProject" class="wb-card">
        <h3>项目 #{{ activeProject.id }}：{{ activeProject.title }}</h3>
        <div class="wb-form-row">
          <select v-model="projectStatusTarget">
            <option v-for="(label, code) in PROJECT_STATUS_LABELS" :key="code" :value="code">{{ label }}</option>
          </select>
          <button type="button" @click="submitProjectStatus">变更项目状态</button>
        </div>
        <div class="wb-form-row">
          <input v-model="newMilestoneForm.title" placeholder="新增里程碑标题" />
          <input v-model="newMilestoneForm.deliverableSummary" placeholder="交付物说明" />
          <button type="button" @click="addMilestone">添加里程碑</button>
        </div>
        <ul v-if="projectMilestones.length" class="wb-list">
          <li v-for="m in projectMilestones" :key="m.id">
            <span>#{{ m.id }} {{ m.title }} [{{ m.status }}] — {{ m.deliverableSummary || '无交付说明' }}</span>
            <div class="wb-actions">
              <button type="button" @click="updateMilestoneStatus(m.id, 'in_progress')">进行中</button>
              <button type="button" @click="updateMilestoneStatus(m.id, 'completed')">完成</button>
              <button type="button" @click="deleteMilestone(m.id)">删除</button>
            </div>
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>

<style scoped>
.wb-page { display: flex; flex-direction: column; gap: 16px; }
.wb-header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; background: #fff; padding: 16px; border-radius: 8px; border: 1px solid #e5e7eb; }
.wb-subtitle { margin: 4px 0 0; color: #6b7280; font-size: 13px; }
.wb-tabs { display: flex; gap: 8px; flex-wrap: wrap; }
.wb-tabs button { padding: 8px 14px; border-radius: 6px; border: 1px solid #d1d5db; background: #f9fafb; cursor: pointer; }
.wb-tabs button.active { background: #1d4ed8; color: #fff; border-color: #1d4ed8; }
.wb-grid, .wb-stack { display: flex; flex-direction: column; gap: 16px; }
.wb-card { background: #fff; padding: 16px; border-radius: 8px; border: 1px solid #e5e7eb; }
.wb-card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.wb-funnel { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
.wb-funnel-item { background: #f8fafc; padding: 12px; border-radius: 6px; display: flex; flex-direction: column; gap: 4px; }
.wb-stage-name { font-size: 12px; color: #64748b; text-transform: uppercase; }
.wb-rates { grid-column: 1 / -1; display: flex; gap: 18px; flex-wrap: wrap; font-size: 13px; color: #334155; padding-top: 8px; }
.wb-form-row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 10px; }
.wb-form-row input, .wb-form-row select { padding: 6px 10px; border: 1px solid #d1d5db; border-radius: 6px; }
.wb-form-row button, .wb-actions button { padding: 6px 12px; border-radius: 6px; border: 1px solid #cbd5e1; background: #f8fafc; cursor: pointer; }
.wb-table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }
.wb-table th, .wb-table td { border-bottom: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; }
.wb-actions { display: flex; gap: 6px; }
.wb-list { list-style: none; padding: 0; margin: 10px 0 0; display: flex; flex-direction: column; gap: 8px; }
.wb-list li { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 10px; background: #f9fafb; border-radius: 6px; }
.wb-alert { padding: 10px 14px; border-radius: 6px; margin: 0; }
.wb-alert.error { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
.wb-alert.success { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
.wb-empty { color: #6b7280; font-size: 13px; }
</style>
