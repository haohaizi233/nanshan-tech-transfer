<script setup>
import { computed, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import AdminPageHeading from '../../components/layout/AdminPageHeading.vue'
import { api, getSessionGeneration } from '../../api/client'
import { createTransferLead as createTransferLeadApi } from '../../api/typedContracts'
import GraphCanvas from '../../components/knowledge-graph/GraphCanvas.vue'
import GraphToolbar from '../../components/knowledge-graph/GraphToolbar.vue'
import GraphLegend from '../../components/knowledge-graph/GraphLegend.vue'
import GraphEntityPanel from '../../components/knowledge-graph/GraphEntityPanel.vue'
import GraphEdgePanel from '../../components/knowledge-graph/GraphEdgePanel.vue'
import GraphPathPanel from '../../components/knowledge-graph/GraphPathPanel.vue'
import GraphAiAssistant from '../../components/knowledge-graph/GraphAiAssistant.vue'
import GraphRelationReview from '../../components/knowledge-graph/GraphRelationReview.vue'
import GraphIndustryAnalysis from '../../components/knowledge-graph/GraphIndustryAnalysis.vue'
import {
  analyzeKgWithAi,
  buildKgFromDb,
  createKgEdge,
  fetchIndustryIntelligence,
  fetchKgEdges,
  fetchKgEntityDetail,
  fetchKgNeighbors,
  fetchKgStats,
  fetchKgSubgraph,
  findKgPaths,
  reviewKgEdge,
  revokeKgEdge,
  searchKgEntities,
} from '../../api/knowledgeGraph'
import { adaptSubgraphToG6, mergeSubgraphs } from '../../utils/knowledge-graph/graphAdapter'
import { getRelationLabel } from '../../utils/knowledge-graph/graphConstants'
import { useGraphFullscreen } from '../../composables/knowledge-graph/useGraphFullscreen'

const activeTab = ref('explore')
const router = useRouter()
const rightTab = ref('detail')
const sideCollapsed = ref(false)

const entityType = ref('achievement')
const entityId = ref('')
const hops = ref(2)
const searchKeyword = ref('')
const searchResults = ref([])
const relationFilter = ref('')
const layoutType = ref('force')

const loading = ref(false)
const searchLoading = ref(false)
const detailLoading = ref(false)
const pathLoading = ref(false)
const errorMsg = ref('')
const noticeMsg = ref('')
const buildStats = ref(null)
const graphStats = ref(null)

const subgraph = ref(null)
const selectedNodeId = ref(null)
const selectedEdgeId = ref(null)
const selectedEntityDetail = ref(null)
const hiddenNodeIds = ref(new Set())
const highlightNodeIds = ref(new Set())
const highlightEdgeIds = ref(new Set())

const pathStart = ref(null)
const pathEnd = ref(null)
const pathMode = ref('bfs')
const pathMaxHops = ref(3)
const pathResult = ref(null)

const aiResult = ref(null)
const aiLoading = ref(false)
let aiAbort = null

const edges = ref([])
const edgeStatusFilter = ref('pending')
const intelligence = ref(null)
const intelligenceDays = ref(90)

const canvasRef = ref(null)
const workspaceRef = ref(null)

let subgraphAbort = null
let detailAbort = null
let searchAbort = null
let searchTimer = null
let searchSeq = 0
let subgraphSeq = 0
let detailSeq = 0
let pathSeq = 0
let kgDisposed = false

const focusNodeId = computed(() => {
  if (subgraph.value?.root) return subgraph.value.root
  if (entityType.value && entityId.value) return `${entityType.value}:${entityId.value}`
  return null
})

const relationOptions = computed(() => {
  const seen = new Set()
  const opts = []
  for (const e of subgraph.value?.edges || []) {
    if (!e.relationType || seen.has(e.relationType)) continue
    seen.add(e.relationType)
    opts.push({ value: e.relationType, label: getRelationLabel(e.relationType, e.relationLabel) })
  }
  return opts
})

const adaptedGraphData = computed(() =>
  adaptSubgraphToG6(subgraph.value, {
    focusNodeId: focusNodeId.value,
    hiddenNodeIds: hiddenNodeIds.value,
    relationFilter: relationFilter.value,
  }),
)

const interactionState = computed(() => ({
  selectedNodeId: selectedNodeId.value,
  selectedEdgeId: selectedEdgeId.value,
  highlightNodeIds: Array.from(highlightNodeIds.value),
  highlightEdgeIds: Array.from(highlightEdgeIds.value),
}))

const selectedNode = computed(
  () => (subgraph.value?.nodes || []).find((n) => n.id === selectedNodeId.value) || null,
)

const selectedEdge = computed(
  () => (subgraph.value?.edges || []).find((e) => e.id === selectedEdgeId.value) || null,
)

function clearAlerts() {
  errorMsg.value = ''
  noticeMsg.value = ''
}

async function runEntitySearch() {
  clearAlerts()
  if (searchAbort) searchAbort.abort()
  searchAbort = new AbortController()
  const seq = ++searchSeq
  const startSessionGen = getSessionGeneration()
  searchLoading.value = true
  try {
    const res = await searchKgEntities(
      {
        entityType: entityType.value,
        keyword: searchKeyword.value.trim(),
        limit: 15,
      },
      { signal: searchAbort.signal },
    )
    if (kgDisposed || seq !== searchSeq || startSessionGen !== getSessionGeneration()) return
    searchResults.value = res?.list || []
  } catch (err) {
    if (err?.name !== 'AbortError' && !kgDisposed && seq === searchSeq) {
      errorMsg.value = err?.message || '实体搜索失败'
    }
  } finally {
    if (seq === searchSeq) searchLoading.value = false
  }
}

function handleSearchKeywordUpdate(val) {
  searchKeyword.value = val
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    if (searchKeyword.value.trim().length >= 1) runEntitySearch()
    else searchResults.value = []
  }, 260)
}

async function pickEntity(item) {
  // 选中即作废在途搜索与防抖计时：晚到的搜索响应不得再填充下拉（浮层保持关闭）
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
  if (searchAbort) searchAbort.abort()
  searchSeq += 1
  searchLoading.value = false
  searchResults.value = []
  entityType.value = item.entityType
  entityId.value = String(item.entityId)
  activeTab.value = 'explore'
  await querySubgraph()
}

async function querySubgraph() {
  clearAlerts()
  if (!entityId.value) return
  if (subgraphAbort) subgraphAbort.abort()
  subgraphAbort = new AbortController()
  const seq = ++subgraphSeq
  const startSessionGen = getSessionGeneration()
  loading.value = true
  hiddenNodeIds.value = new Set()
  highlightNodeIds.value = new Set()
  highlightEdgeIds.value = new Set()
  try {
    const res = await fetchKgSubgraph(
      {
        entityType: entityType.value,
        entityId: Number(entityId.value),
        hops: hops.value,
      },
      { signal: subgraphAbort.signal },
    )
    if (kgDisposed || seq !== subgraphSeq || startSessionGen !== getSessionGeneration()) return
    subgraph.value = res || null
    const rootId = res?.root || `${entityType.value}:${entityId.value}`
    selectedNodeId.value = rootId
    selectedEdgeId.value = null
    await loadNodeDetail(rootId)
  } catch (err) {
    if (err?.name !== 'AbortError' && !kgDisposed && seq === subgraphSeq && startSessionGen === getSessionGeneration()) {
      errorMsg.value = err?.message || '查询知识图谱失败'
    }
  } finally {
    if (!kgDisposed && seq === subgraphSeq && startSessionGen === getSessionGeneration()) {
      loading.value = false
    }
  }
}

async function loadNodeDetail(nodeId) {
  const [et, eid] = String(nodeId || '').split(':')
  if (!et || !eid) return
  if (detailAbort) detailAbort.abort()
  detailAbort = new AbortController()
  const seq = ++detailSeq
  const startSessionGen = getSessionGeneration()
  detailLoading.value = true
  try {
    const res = await fetchKgEntityDetail(et, Number(eid), { signal: detailAbort.signal })
    if (kgDisposed || seq !== detailSeq || startSessionGen !== getSessionGeneration()) return
    selectedEntityDetail.value = res || null
  } catch (err) {
    if (err?.name !== 'AbortError' && !kgDisposed && seq === detailSeq && startSessionGen === getSessionGeneration()) {
      selectedEntityDetail.value = null
    }
  } finally {
    if (!kgDisposed && seq === detailSeq && startSessionGen === getSessionGeneration()) {
      detailLoading.value = false
    }
  }
}

async function handleNodeClick(nodeId) {
  selectedNodeId.value = nodeId
  selectedEdgeId.value = null
  rightTab.value = 'detail'
  if (sideCollapsed.value) sideCollapsed.value = false
  await loadNodeDetail(nodeId)
}

async function handleNodeDblClick(nodeId) {
  const [et, eid] = String(nodeId || '').split(':')
  if (!et || !eid) return
  loading.value = true
  try {
    const extra = await fetchKgNeighbors({ entityType: et, entityId: Number(eid), limit: 25 })
    subgraph.value = mergeSubgraphs(subgraph.value, extra)
    noticeMsg.value = `已增量展开 ${et}#${eid} 的一跳关联`
  } catch (err) {
    errorMsg.value = err?.message || '增量展开失败'
  } finally {
    loading.value = false
  }
}

function handleEdgeClick(edgeId) {
  selectedEdgeId.value = edgeId
  selectedNodeId.value = null
  rightTab.value = 'detail'
  if (sideCollapsed.value) sideCollapsed.value = false
}

function handleContextAction({ action, nodeId }) {
  const node = (subgraph.value?.nodes || []).find((n) => n.id === nodeId)
  if (!node) return
  if (action === 'detail') {
    handleNodeClick(nodeId)
  } else if (action === 'center') {
    entityType.value = node.entityType
    entityId.value = String(node.entityId)
    querySubgraph()
  } else if (action === 'expand') {
    handleNodeDblClick(nodeId)
  } else if (action === 'pathStart') {
    pathStart.value = node
    rightTab.value = 'path'
    sideCollapsed.value = false
  } else if (action === 'pathEnd') {
    pathEnd.value = node
    rightTab.value = 'path'
    sideCollapsed.value = false
  } else if (action === 'ai') {
    selectedNodeId.value = nodeId
    rightTab.value = 'ai'
    sideCollapsed.value = false
  } else if (action === 'hide') {
    const next = new Set(hiddenNodeIds.value)
    next.add(nodeId)
    hiddenNodeIds.value = next
  }
}

async function runShortestPath() {
  if (!pathStart.value || !pathEnd.value) return
  clearAlerts()
  const seq = ++pathSeq
  const startSessionGen = getSessionGeneration()
  pathLoading.value = true
  try {
    const res = await findKgPaths({
      srcType: pathStart.value.entityType,
      srcId: Number(pathStart.value.entityId),
      dstType: pathEnd.value.entityType,
      dstId: Number(pathEnd.value.entityId),
      maxHops: pathMaxHops.value,
      mode: pathMode.value,
    })
    if (kgDisposed || seq !== pathSeq || startSessionGen !== getSessionGeneration()) return
    pathResult.value = res || null
    if (res?.found && res.paths?.length) {
      applyPathHighlight(res.paths[0])
    } else {
      highlightNodeIds.value = new Set()
      highlightEdgeIds.value = new Set()
    }
  } catch (err) {
    if (!kgDisposed && seq === pathSeq && startSessionGen === getSessionGeneration()) {
      errorMsg.value = err?.message || '最短路径分析失败'
    }
  } finally {
    if (!kgDisposed && seq === pathSeq && startSessionGen === getSessionGeneration()) {
      pathLoading.value = false
    }
  }
}

function applyPathHighlight(path) {
  highlightNodeIds.value = new Set(path.nodeIds || [])
  highlightEdgeIds.value = new Set(path.edgeIds || [])
}

function clearPathHighlight() {
  pathResult.value = null
  highlightNodeIds.value = new Set()
  highlightEdgeIds.value = new Set()
}

async function runAiAnalyze(question) {
  clearAlerts()
  if (aiAbort) aiAbort.abort()
  aiAbort = new AbortController()
  aiLoading.value = true
  try {
    const focus = selectedNode.value
    const res = await analyzeKgWithAi(
      {
        query: question,
        entityType: focus?.entityType || entityType.value || null,
        entityId: focus?.entityId ? Number(focus.entityId) : entityId.value ? Number(entityId.value) : null,
        hops: hops.value,
        targetEntityType: pathEnd.value?.entityType || null,
        targetEntityId: pathEnd.value?.entityId ? Number(pathEnd.value.entityId) : null,
      },
      { signal: aiAbort.signal },
    )
    aiResult.value = res || null
    if (res?.highlightNodeIds?.length || res?.highlightEdgeIds?.length) {
      highlightNodeIds.value = new Set(res.highlightNodeIds || [])
      highlightEdgeIds.value = new Set(res.highlightEdgeIds || [])
    }
  } catch (err) {
    if (err?.name !== 'AbortError') {
      errorMsg.value = err?.message || 'AI 图谱分析失败'
    }
  } finally {
    aiLoading.value = false
  }
}

function cancelAiAnalyze() {
  if (aiAbort) aiAbort.abort()
  aiLoading.value = false
}

function highlightSingleEvidence(ev) {
  if (ev?.edgeId) {
    highlightEdgeIds.value = new Set([ev.edgeId])
  }
}

async function submitSuggestedEdge(sr) {
  clearAlerts()
  try {
    await createKgEdge({
      srcType: sr.srcType,
      srcId: sr.srcId,
      relationType: sr.relationType,
      dstType: sr.dstType,
      dstId: sr.dstId,
      relationSource: 'ai_suggested',
      confidence: sr.confidence,
      reviewStatus: 'pending',
      evidenceNote: sr.reason,
    })
    noticeMsg.value = 'AI 建议关系已提交至「关系治理」待审核队列'
    await Promise.all([loadEdges(), loadStats()])
  } catch (err) {
    errorMsg.value = err?.message || '提交建议关系失败'
  }
}

function handleOpenBusinessDetail(node) {
  if (!node?.entityType) return
  const routeMap = {
    achievement: '/admin/achievements',
    demand: '/admin/requirements',
    institution: '/admin/institutions',
  }
  const path = routeMap[node.entityType]
  if (path) {
    router.push({ path, query: { keyword: node.label || String(node.entityId || '') } })
  }
}

async function handleTriggerBidirectionalMatch(node) {
  if (!node?.entityType || !node?.entityId) return
  clearAlerts()
  try {
    const res = await api('/admin/transfer-ops/matches/tasks', {
      method: 'POST',
      body: {
        sourceType: node.entityType,
        sourceId: Number(node.entityId),
        idempotencyKey: `kg-${node.entityType}-${node.entityId}-${Date.now()}`,
      },
    })
    noticeMsg.value = `已发起双向匹配任务 #${res?.id || ''}`
  } catch (err) {
    errorMsg.value = err?.message || '发起双向匹配失败'
  }
}

async function handleCreateTransferLead(node) {
  if (!node?.entityType || !node?.entityId) return
  clearAlerts()
  try {
    const body = {
      sourceType: 'manual',
      priority: 'normal',
      summary: `来自知识图谱探索：${node.label || `${node.entityType}#${node.entityId}`}`,
    }
    if (node.entityType === 'achievement') body.achievementId = Number(node.entityId)
    if (node.entityType === 'demand') body.demandId = Number(node.entityId)
    const res = await createTransferLeadApi(body)
    noticeMsg.value = `已创建转化线索 #${res?.id || ''}`
  } catch (err) {
    errorMsg.value = err?.message || '创建转化线索失败'
  }
}

async function triggerBuild() {
  clearAlerts()
  loading.value = true
  try {
    const res = await buildKgFromDb()
    buildStats.value = res || null
    noticeMsg.value = '知识图谱已同步构建'
    await Promise.all([loadEdges(), loadStats()])
    if (entityId.value) await querySubgraph()
  } catch (err) {
    errorMsg.value = err?.message || '知识图谱构建失败'
  } finally {
    loading.value = false
  }
}

async function loadEdges() {
  try {
    const res = await fetchKgEdges(edgeStatusFilter.value ? { reviewStatus: edgeStatusFilter.value } : undefined)
    edges.value = res?.list || []
    return true
  } catch (err) {
    errorMsg.value = err?.message || '加载关系边失败'
    return false
  }
}

async function handleReviewEdge(edgeId, decision) {
  clearAlerts()
  try {
    await reviewKgEdge(edgeId, decision)
    noticeMsg.value = `关系边 #${edgeId} 已${decision === 'approved' ? '通过' : '驳回'}`
    await Promise.all([loadEdges(), loadStats()])
    if (entityId.value) await querySubgraph()
  } catch (err) {
    errorMsg.value = err?.message || '审核关系边失败'
  }
}

async function handleRevokeEdge(edgeId) {
  clearAlerts()
  try {
    await revokeKgEdge(edgeId)
    noticeMsg.value = `关系边 #${edgeId} 已撤销`
    await Promise.all([loadEdges(), loadStats()])
    if (entityId.value) await querySubgraph()
  } catch (err) {
    errorMsg.value = err?.message || '撤销关系边失败'
  }
}

async function loadIntelligence() {
  try {
    const res = await fetchIndustryIntelligence({ days: intelligenceDays.value })
    intelligence.value = res || null
    return true
  } catch (err) {
    errorMsg.value = err?.message || '加载产业情报失败'
    return false
  }
}

async function loadStats() {
  try {
    graphStats.value = await fetchKgStats()
  } catch {
    graphStats.value = null
  }
}

async function bootstrapInitialEntity() {
  try {
    const res = await searchKgEntities({ entityType: 'achievement', keyword: '', limit: 5 })
    const first = (res?.list || []).find((item) => item.status === 'published') || (res?.list || [])[0]
    if (first) {
      entityType.value = first.entityType
      entityId.value = String(first.entityId)
      await querySubgraph()
    }
  } catch {
    // Keep clean empty state if search fails
  }
}

function resetCanvas() {
  hiddenNodeIds.value = new Set()
  highlightNodeIds.value = new Set()
  highlightEdgeIds.value = new Set()
  relationFilter.value = ''
  canvasRef.value?.fitView()
}

// 统一原生全屏状态管理：isFullscreen 只表示真实浏览器全屏状态，
// Esc 退出 / 浏览器强制退出均通过 fullscreenchange 同步。
const fullscreen = useGraphFullscreen(workspaceRef, {
  onChange(active) {
    canvasRef.value?.noteResizeReason(active ? 'fullscreen-enter' : 'fullscreen-exit')
  },
})
const isFullscreen = fullscreen.isFullscreen
const fullscreenError = fullscreen.error

async function toggleFullscreen() {
  // 先登记尺寸变化原因，让 ResizeObserver 按「全屏进入/退出」策略处理相机
  canvasRef.value?.noteResizeReason(isFullscreen.value ? 'fullscreen-exit' : 'fullscreen-enter')
  await fullscreen.toggle()
}

let edgesStatus = 'idle' // 'idle' | 'loading' | 'ready' | 'failed'
let intelligenceStatus = 'idle'

watch(activeTab, (tab) => {
  if (tab === 'governance' && edgesStatus !== 'ready' && edgesStatus !== 'loading') {
    edgesStatus = 'loading'
    void loadEdges().then((ok) => {
      edgesStatus = ok ? 'ready' : 'failed'
    })
  } else if (tab === 'intelligence' && intelligenceStatus !== 'ready' && intelligenceStatus !== 'loading') {
    intelligenceStatus = 'loading'
    void loadIntelligence().then((ok) => {
      intelligenceStatus = ok ? 'ready' : 'failed'
    })
  }
})

// 侧栏收起 / 展开时保持观察中心，利用新增空间，不重置视口
watch(sideCollapsed, (collapsed) => {
  canvasRef.value?.noteResizeReason(collapsed ? 'panel-collapse' : 'panel-expand')
})

onMounted(async () => {
  await Promise.all([loadStats(), bootstrapInitialEntity()])
})

// KeepAlive 停用 / 离开页面：退出工作台全屏并清理监听
onDeactivated(() => {
  fullscreen.deactivate()
})

onBeforeUnmount(() => {
  kgDisposed = true
  if (subgraphAbort) subgraphAbort.abort()
  if (detailAbort) detailAbort.abort()
  if (searchAbort) searchAbort.abort()
  if (aiAbort) aiAbort.abort()
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<template>
  <div class="kg-page">
    <!-- 第一层：统一页面标题卡片 -->
    <AdminPageHeading
      title="科技知识图谱"
      description="探索科技成果、技术需求与机构间的多维关联"
      icon="knowledgeGraph"
    >
      <div class="kg-head-actions">
        <button type="button" class="primary-btn" :disabled="loading" @click="triggerBuild">自动构建</button>
        <button type="button" class="default-btn" :disabled="loading" @click="querySubgraph">同步图谱</button>
      </div>
    </AdminPageHeading>

    <!-- 第二层：业务模块 Tabs -->
    <div class="kg-tabs-bar">
      <nav class="kg-tabs" aria-label="知识图谱模块">
        <button type="button" :class="{ active: activeTab === 'explore' }" @click="activeTab = 'explore'">图谱探索</button>
        <button type="button" :class="{ active: activeTab === 'governance' }" @click="activeTab = 'governance'">关系治理</button>
        <button type="button" :class="{ active: activeTab === 'intelligence' }" @click="activeTab = 'intelligence'">产业供需分析</button>
      </nav>
      <div v-if="graphStats" class="kg-stats-pills">
        <span>已生效边 {{ graphStats.approvedEdges }}</span>
        <span>待审核 AI 边 {{ graphStats.pendingEdges }}</span>
        <span>公开成果 {{ graphStats.publishedAchievements }} / 需求 {{ graphStats.publishedDemands }}</span>
      </div>
    </div>

    <p v-if="buildStats" class="kg-banner info">
      本次同步：新增/更新边 {{ buildStats.upsertedEdges }} 条，机构别名 {{ buildStats.upsertedAliases }} 条，清理失效边 {{ buildStats.cleanedEdges }} 条
    </p>
    <p v-if="errorMsg" class="kg-banner error">{{ errorMsg }}</p>
    <p v-if="fullscreenError" class="kg-banner error">{{ fullscreenError }}</p>
    <p v-if="noticeMsg" class="kg-banner success">{{ noticeMsg }}</p>

    <!-- 第三层：图谱探索主工作区（75% 画布 + 25% 侧栏） -->
    <div v-show="activeTab === 'explore'" ref="workspaceRef" :class="['kg-workspace', { collapsed: sideCollapsed }]">
      <section class="panel kg-main-card">
        <GraphToolbar
          :entity-type="entityType"
          :search-keyword="searchKeyword"
          :search-results="searchResults"
          :search-loading="searchLoading"
          :hops="hops"
          :relation-filter="relationFilter"
          :relation-options="relationOptions"
          :layout-type="layoutType"
          :loading="loading"
          :is-fullscreen="isFullscreen"
          @update:entity-type="entityType = $event"
          @update:search-keyword="handleSearchKeywordUpdate"
          @update:hops="(v) => { hops = v; querySubgraph() }"
          @update:relation-filter="relationFilter = $event"
          @search="runEntitySearch"
          @pick-entity="pickEntity"
          @switch-layout="layoutType = $event"
          @reset="resetCanvas"
          @fit-view="canvasRef?.fitView()"
          @toggle-fullscreen="toggleFullscreen"
        />

        <GraphCanvas
          ref="canvasRef"
          :graph-data="adaptedGraphData"
          :interaction-state="interactionState"
          :focus-node-id="focusNodeId"
          :loading="loading"
          :has-error="Boolean(errorMsg && !subgraph)"
          :error-msg="errorMsg"
          :layout-type="layoutType"
          :is-fullscreen="isFullscreen"
          @node-click="handleNodeClick"
          @node-dbl-click="handleNodeDblClick"
          @edge-click="handleEdgeClick"
          @search-default="runEntitySearch"
          @build-graph="triggerBuild"
          @switch-layout="layoutType = $event"
          @context-action="handleContextAction"
        />

        <!-- 第四层：图谱图例与运行信息 -->
        <GraphLegend
          :node-count="adaptedGraphData.nodes.length"
          :edge-count="adaptedGraphData.edges.length"
          :truncated="Boolean(subgraph?.truncated)"
        />
      </section>

      <aside v-if="!sideCollapsed" class="panel kg-side-card">
        <header class="kg-side-head">
          <div class="kg-side-tabs">
            <button type="button" :class="{ active: rightTab === 'detail' }" @click="rightTab = 'detail'">节点详情</button>
            <button type="button" :class="{ active: rightTab === 'path' }" @click="rightTab = 'path'">路径分析</button>
            <button type="button" :class="{ active: rightTab === 'ai' }" @click="rightTab = 'ai'">AI 分析</button>
          </div>
          <button type="button" class="kg-collapse-btn" title="收起侧栏" @click="sideCollapsed = true">×</button>
        </header>

        <div class="kg-side-scroll">
          <template v-if="rightTab === 'detail'">
            <GraphEdgePanel
              v-if="selectedEdge"
              :edge="selectedEdge"
              @review-edge="handleReviewEdge"
              @revoke-edge="handleRevokeEdge"
            />
            <GraphEntityPanel
              v-else
              :entity="selectedNode"
              :detail="selectedEntityDetail"
              :loading="detailLoading"
              @expand-neighbors="(n) => handleNodeDblClick(n.id)"
              @focus-center="(n) => { entityType = n.entityType; entityId = String(n.entityId); querySubgraph() }"
              @set-path-start="(n) => { pathStart = n; rightTab = 'path' }"
              @set-path-end="(n) => { pathEnd = n; rightTab = 'path' }"
              @open-ai-analyze="(n) => { selectedNodeId = n.id; rightTab = 'ai' }"
              @open-business-detail="handleOpenBusinessDetail"
              @trigger-bidirectional-match="handleTriggerBidirectionalMatch"
              @create-transfer-lead="handleCreateTransferLead"
            />
          </template>
          <GraphPathPanel
            v-else-if="rightTab === 'path'"
            :path-start="pathStart"
            :path-end="pathEnd"
            :mode="pathMode"
            :max-hops="pathMaxHops"
            :path-result="pathResult"
            :loading="pathLoading"
            @update:mode="pathMode = $event"
            @update:max-hops="pathMaxHops = $event"
            @run-path="runShortestPath"
            @clear-path="clearPathHighlight"
            @highlight-path="applyPathHighlight"
          />
          <GraphAiAssistant
            v-else-if="rightTab === 'ai'"
            :focus-entity="selectedNode"
            :result="aiResult"
            :loading="aiLoading"
            @ask="runAiAnalyze"
            @cancel="cancelAiAnalyze"
            @highlight-evidence="highlightSingleEvidence"
            @submit-suggested-edge="submitSuggestedEdge"
          />
        </div>
      </aside>

      <button
        v-else
        type="button"
        class="default-btn kg-expand-side-btn"
        @click="sideCollapsed = false"
      >
        展开详情
      </button>
    </div>

    <GraphRelationReview
      v-if="activeTab === 'governance'"
      :edges="edges"
      :status-filter="edgeStatusFilter"
      :loading="loading"
      @update:status-filter="(v) => { edgeStatusFilter = v; loadEdges() }"
      @refresh="loadEdges"
      @review-edge="handleReviewEdge"
      @revoke-edge="handleRevokeEdge"
      @inspect-entity="pickEntity"
    />

    <GraphIndustryAnalysis
      v-if="activeTab === 'intelligence'"
      :intelligence="intelligence"
      :days="intelligenceDays"
      :loading="loading"
      @update:days="(v) => { intelligenceDays = v; loadIntelligence() }"
      @refresh="loadIntelligence"
      @explore-domain="(d) => { entityType = 'technology'; searchKeyword = d; activeTab = 'explore'; runEntitySearch() }"
    />
  </div>
</template>

<style scoped>
.kg-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.kg-head-actions {
  display: flex;
  gap: 10px;
}

.kg-head-actions button {
  padding: 9px 16px;
  font-size: 13px;
}

.kg-tabs-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.kg-tabs {
  display: inline-flex;
  gap: 6px;
  padding: 5px;
  border: 1px solid var(--admin-border);
  border-radius: 14px;
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow);
}

.kg-tabs button {
  padding: 8px 16px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.kg-tabs button.active {
  background: var(--admin-primary);
  color: #fff;
  box-shadow: 0 4px 10px #1868e738;
}

.kg-stats-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--admin-muted);
}

.kg-stats-pills span {
  padding: 5px 10px;
  border: 1px solid var(--admin-border);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.85);
}

.kg-banner {
  margin: 0;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 13px;
}

.kg-banner.info {
  background: #eff6ff;
  color: #1e40af;
}

.kg-banner.error {
  background: #fef2f2;
  color: #b91c1c;
}

.kg-banner.success {
  background: #ecfdf5;
  color: #047857;
}

/* ============ 工作台高度布局体系 ============
   普通模式：高度由工作台外层统一决定，主图谱区域与右侧详情区域等高；
   全屏模式：根容器覆盖整个全屏区域，高度不再使用 330px/220px 固定扣减。 */
.kg-workspace {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 344px;
  grid-template-rows: minmax(0, 1fr);
  gap: 12px;
  min-width: 0;
  min-height: 0;
  height: clamp(560px, calc(100vh - 300px), 880px);
}

.kg-workspace.collapsed {
  grid-template-columns: minmax(0, 1fr);
}

.kg-workspace:fullscreen {
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  padding: 12px;
  margin: 0;
  background: #eef3f9;
  grid-template-rows: minmax(0, 1fr);
  overflow: hidden;
}

.kg-workspace:fullscreen::backdrop {
  background: #eef3f9;
}

.kg-main-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
  border: 1px solid var(--admin-border);
}

.kg-workspace:fullscreen .kg-main-card {
  height: 100%;
  min-height: 0;
}

.kg-side-card {
  display: flex;
  flex-direction: column;
  height: 100%;
  max-height: none;
  min-height: 0;
  overflow: hidden;
  border: 1px solid var(--admin-border);
}

.kg-workspace:fullscreen .kg-side-card {
  height: 100%;
  max-height: none;
  min-height: 0;
}

.kg-side-head {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid var(--admin-border);
}

.kg-side-tabs {
  display: flex;
  gap: 4px;
}

.kg-side-tabs button {
  padding: 6px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}

.kg-side-tabs button.active {
  background: #e8f1ff;
  color: #0868f5;
}

.kg-collapse-btn {
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 18px;
  cursor: pointer;
}

.kg-collapse-btn:hover {
  background: #eef5ff;
}

/* 侧栏内容独立滚动：Tab 头部常驻可见 */
.kg-side-scroll {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 14px;
}

.kg-expand-side-btn {
  position: absolute;
  top: 62px;
  right: 14px;
  z-index: 20;
  padding: 6px 12px;
  font-size: 12px;
}

@media (max-width: 1180px) {
  .kg-workspace {
    grid-template-columns: minmax(0, 1fr);
    height: auto;
  }
  .kg-main-card {
    height: clamp(480px, calc(100vh - 300px), 760px);
  }
  .kg-side-card {
    max-height: 520px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .kg-side-tabs button {
    transition: none;
  }
}
</style>
