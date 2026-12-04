<script setup>
import { ref } from 'vue'
import { api } from '../../api/client'

const entityType = ref('achievement')
const entityId = ref('')
const hops = ref(2)
const loading = ref(false)
const errorMsg = ref('')
const subgraph = ref(null)
const intelligence = ref(null)

const SOURCE_LABELS = {
  confirmed_fact: '已核验事实',
  rule_inferred: '规则推断',
  ai_suggested: 'AI 建议（待核验）',
}

async function querySubgraph() {
  errorMsg.value = ''
  if (!entityId.value) {
    errorMsg.value = '请输入节点 ID'
    return
  }
  loading.value = true
  try {
    const res = await api.get('/admin/knowledge-graph/subgraph', {
      params: {
        entityType: entityType.value,
        entityId: Number(entityId.value),
        hops: hops.value,
      },
    })
    subgraph.value = res.data?.data || res.data || null
  } catch (err) {
    errorMsg.value = err?.message || '查询知识图谱失败'
  } finally {
    loading.value = false
  }
}

async function loadIntelligence() {
  errorMsg.value = ''
  loading.value = true
  try {
    const res = await api.get('/admin/knowledge-graph/industry-intelligence')
    intelligence.value = res.data?.data || res.data || null
  } catch (err) {
    errorMsg.value = err?.message || '加载产业情报失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="kg-page">
    <section class="kg-card">
      <h2>科技知识图谱与多跳关系查询</h2>
      <div class="kg-controls">
        <select v-model="entityType">
          <option value="achievement">成果</option>
          <option value="demand">需求</option>
          <option value="institution">机构</option>
          <option value="inventor">发明人</option>
          <option value="technology">技术主题</option>
        </select>
        <input v-model="entityId" type="number" min="1" placeholder="输入实体 ID" />
        <select v-model.number="hops">
          <option :value="1">1 跳</option>
          <option :value="2">2 跳</option>
          <option :value="3">3 跳</option>
        </select>
        <button type="button" :disabled="loading" @click="querySubgraph">查询子图</button>
        <button type="button" :disabled="loading" @click="loadIntelligence">加载产业情报</button>
      </div>
      <p v-if="errorMsg" class="kg-error">{{ errorMsg }}</p>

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

    <section v-if="intelligence" class="kg-card">
      <h3>产业供需缺口分析</h3>
      <p class="kg-disclaimer">
        口径：{{ intelligence.disclaimer?.coverageScope }}（{{ intelligence.disclaimer?.period }}）—
        {{ intelligence.disclaimer?.definition }}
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
          <tr v-for="row in intelligence.domains" :key="row.domain">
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
.kg-controls { display: flex; gap: 8px; flex-wrap: wrap; margin: 12px 0; }
.kg-error { color: #dc2626; }
.kg-badge { margin-left: 8px; padding: 2px 6px; border-radius: 4px; background: #eff6ff; color: #1d4ed8; font-size: 12px; }
.kg-disclaimer { font-size: 12px; color: #6b7280; margin-bottom: 8px; }
.kg-table { width: 100%; border-collapse: collapse; }
.kg-table th, .kg-table td { border-bottom: 1px solid #e5e7eb; padding: 8px; text-align: left; }
</style>
