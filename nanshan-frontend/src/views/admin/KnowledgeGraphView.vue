<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../../api/client'

const entityType = ref('achievement')
const entityId = ref('')
const hops = ref(2)
const searchKeyword = ref('')
const searchResults = ref([])
const loading = ref(false)
const errorMsg = ref('')
const noticeMsg = ref('')
const buildStats = ref(null)
const subgraph = ref(null)
const intelligence = ref(null)
const domainFilter = ref('')
const edges = ref([])
const edgeStatusFilter = ref('pending')

const SOURCE_LABELS = {
  confirmed_fact: '已核验事实',
  rule_inferred: '规则推断',
  ai_suggested: 'AI 建议（待核验）',
}

const filteredDomains = computed(() => {
  const list = intelligence.value?.domains || []
  const kw = domainFilter.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter(item => String(item.domain || '').toLowerCase().includes(kw))
})

async function searchEntities() {
  errorMsg.value = ''
  loading.value = true
  try {
    const res = await api('/admin/knowledge-graph/entities/search', {
      params: { entityType: entityType.value, keyword: searchKeyword.value.trim(), limit: 15 },
    })
    searchResults.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '实体搜索失败'
  } finally {
    loading.value = false
  }
}

function pickEntity(item) {
  entityType.value = item.entityType
  entityId.value = String(item.entityId)
  querySubgraph()
}

async function triggerBuild() {
  errorMsg.value = ''
  noticeMsg.value = ''
  loading.value = true
  try {
    const res = await api('/admin/knowledge-graph/build', { method: 'POST' })
    buildStats.value = res || null
    noticeMsg.value = '知识图谱已同步构建'
    await loadEdges()
  } catch (err) {
    errorMsg.value = err?.message || '知识图谱构建失败'
  } finally {
    loading.value = false
  }
}

async function querySubgraph() {
  errorMsg.value = ''
  if (!entityId.value) {
    errorMsg.value = '请输入节点 ID'
    return
  }
  loading.value = true
  try {
    const res = await api('/admin/knowledge-graph/subgraph', {
      params: {
        entityType: entityType.value,
        entityId: Number(entityId.value),
        hops: hops.value,
      },
    })
    subgraph.value = res || null
  } catch (err) {
    errorMsg.value = err?.message || '查询知识图谱失败'
  } finally {
    loading.value = false
  }
}

async function loadEdges() {
  errorMsg.value = ''
  try {
    const res = await api('/admin/knowledge-graph/edges', {
      params: edgeStatusFilter.value ? { reviewStatus: edgeStatusFilter.value } : undefined,
    })
    edges.value = res?.list || []
  } catch (err) {
    errorMsg.value = err?.message || '加载关系边失败'
  }
}

async function reviewEdge(edgeId, decision) {
  errorMsg.value = ''
  noticeMsg.value = ''
  try {
    await api(`/admin/knowledge-graph/edges/${edgeId}/review`, {
      method: 'POST',
      body: { decision },
    })
    noticeMsg.value = `关系边 #${edgeId} 已${decision === 'approved' ? '通过' : '驳回'}`
    await loadEdges()
  } catch (err) {
    errorMsg.value = err?.message || '审核关系边失败'
  }
}

async function revokeEdge(edgeId) {
  errorMsg.value = ''
  noticeMsg.value = ''
  try {
    await api(`/admin/knowledge-graph/edges/${edgeId}/revoke`, { method: 'POST' })
    noticeMsg.value = `关系边 #${edgeId} 已撤销`
    await loadEdges()
  } catch (err) {
    errorMsg.value = err?.message || '撤销关系边失败'
  }
}

async function loadIntelligence() {
  errorMsg.value = ''
  loading.value = true
  try {
    const res = await api('/admin/knowledge-graph/industry-intelligence')
    intelligence.value = res || null
  } catch (err) {
    errorMsg.value = err?.message || '加载产业情报失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  loadEdges()
  loadIntelligence()
})
</script>

<template>
  <div class="kg-page">
    <section class="kg-card">
      <div class="kg-head">
        <h2>科技知识图谱与多跳关系查询</h2>
        <button type="button" :disabled="loading" @click="triggerBuild">自动构建 / 同步图谱</button>
      </div>

      <p v-if="buildStats" class="kg-hint">
        本次同步：新增/更新边 {{ buildStats.upsertedEdges }} 条，机构别名 {{ buildStats.upsertedAliases }} 条，清理失效边 {{ buildStats.cleanedEdges }} 条
      </p>

      <div class="kg-controls">
        <select v-model="entityType">
          <option value="achievement">成果</option>
          <option value="demand">需求</option>
          <option value="institution">机构</option>
          <option value="inventor">发明人</option>
          <option value="technology">技术主题</option>
        </select>
        <input v-model="searchKeyword" placeholder="按名称搜索实体" />
        <button type="button" :disabled="loading" @click="searchEntities">搜索实体</button>
        <input v-model="entityId" type="number" min="1" placeholder="输入实体 ID" />
        <select v-model.number="hops">
          <option :value="1">1 跳</option>
          <option :value="2">2 跳</option>
          <option :value="3">3 跳</option>
        </select>
        <button type="button" :disabled="loading" @click="querySubgraph">查询子图</button>
        <button type="button" :disabled="loading" @click="loadIntelligence">刷新产业情报</button>
      </div>

      <div v-if="searchResults.length" class="kg-search-list">
        <button
          v-for="item in searchResults"
          :key="`${item.entityType}-${item.entityId}`"
          type="button"
          class="kg-chip"
          @click="pickEntity(item)"
        >
          {{ item.entityType }}#{{ item.entityId }} {{ item.label }}
        </button>
      </div>

      <p v-if="errorMsg" class="kg-error">{{ errorMsg }}</p>
      <p v-if="noticeMsg" class="kg-notice">{{ noticeMsg }}</p>

      <div v-if="subgraph" class="kg-result">
        <p>节点数：{{ subgraph.nodes?.length || 0 }}，关系边数：{{ subgraph.edges?.length || 0 }}</p>
        <ul v-if="subgraph.edges?.length">
          <li v-for="(edge, idx) in subgraph.edges" :key="idx">
            {{ edge.srcType }}#{{ edge.srcId }} —[{{ edge.relationType }}]→ {{ edge.dstType }}#{{ edge.dstId }}
            <span class="kg-badge">{{ SOURCE_LABELS[edge.relationSource] || edge.relationSource }}</span>
          </li>
        </ul>
      </div>
    </section>

    <section class="kg-card">
      <div class="kg-head">
        <h3>关系边治理与 AI 建议审核</h3>
        <div class="kg-controls">
          <select v-model="edgeStatusFilter" @change="loadEdges">
            <option value="">全部状态</option>
            <option value="pending">待审核（AI建议）</option>
            <option value="approved">已生效</option>
            <option value="rejected">已驳回/撤销</option>
          </select>
          <button type="button" @click="loadEdges">刷新</button>
        </div>
      </div>
      <table v-if="edges.length" class="kg-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>关系三元组</th>
            <th>来源</th>
            <th>置信度</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="e in edges" :key="e.id">
            <td>#{{ e.id }}</td>
            <td>{{ e.srcType }}#{{ e.srcId }} —[{{ e.relationType }}]→ {{ e.dstType }}#{{ e.dstId }}</td>
            <td>{{ SOURCE_LABELS[e.relationSource] || e.relationSource }}</td>
            <td>{{ e.confidence }}</td>
            <td>{{ e.reviewStatus }}</td>
            <td class="kg-actions">
              <button v-if="e.reviewStatus === 'pending'" type="button" @click="reviewEdge(e.id, 'approved')">通过</button>
              <button v-if="e.reviewStatus === 'pending'" type="button" @click="reviewEdge(e.id, 'rejected')">驳回</button>
              <button v-if="e.reviewStatus === 'approved'" type="button" @click="revokeEdge(e.id)">撤销</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="kg-hint">当前筛选下暂无图谱关系边</p>
    </section>

    <section v-if="intelligence" class="kg-card">
      <div class="kg-head">
        <h3>产业供需缺口分析</h3>
        <input v-model="domainFilter" placeholder="按领域名称过滤" />
      </div>
      <p class="kg-disclaimer">
        口径：{{ intelligence.disclaimer?.coverageScope }}（{{ intelligence.disclaimer?.period }}）—
        {{ intelligence.disclaimer?.definition }}（{{ intelligence.disclaimer?.freshnessNote }}）
      </p>
      <table class="kg-table">
        <thead>
          <tr>
            <th>领域</th>
            <th>成果数</th>
            <th>需求数</th>
            <th>供需缺口指数</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in filteredDomains" :key="row.domain">
            <td>{{ row.domain }}</td>
            <td>{{ row.achievementCount }}</td>
            <td>{{ row.demandCount }}</td>
            <td>{{ row.gapIndex }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped>
.kg-page { display: flex; flex-direction: column; gap: 16px; }
.kg-card { background: #fff; border-radius: 8px; padding: 16px; border: 1px solid #e5e7eb; }
.kg-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.kg-controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.kg-controls input, .kg-controls select, .kg-head input { padding: 6px 10px; border: 1px solid #d1d5db; border-radius: 6px; }
.kg-controls button, .kg-head button, .kg-actions button { padding: 6px 12px; border-radius: 6px; border: 1px solid #cbd5e1; background: #f8fafc; cursor: pointer; }
.kg-search-list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.kg-chip { padding: 4px 10px; border-radius: 999px; border: 1px solid #bfdbfe; background: #eff6ff; color: #1d4ed8; cursor: pointer; font-size: 12px; }
.kg-badge { margin-left: 8px; padding: 2px 6px; border-radius: 4px; background: #f1f5f9; font-size: 12px; }
.kg-table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }
.kg-table th, .kg-table td { border-bottom: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; }
.kg-actions { display: flex; gap: 6px; }
.kg-error { color: #b91c1c; margin-top: 8px; }
.kg-notice { color: #047857; margin-top: 8px; }
.kg-hint, .kg-disclaimer { color: #64748b; font-size: 13px; margin: 6px 0; }
</style>
