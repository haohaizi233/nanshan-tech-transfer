<script setup>
import { computed, ref } from 'vue'
import { getEntityMeta } from '../../utils/knowledge-graph/graphConstants'

const props = defineProps({
  entity: { type: Object, default: null },
  detail: { type: Object, default: null },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits([
  'expandNeighbors',
  'focusCenter',
  'setPathStart',
  'setPathEnd',
  'openAiAnalyze',
  'openBusinessDetail',
  'triggerBidirectionalMatch',
  'createTransferLead',
])

const summaryExpanded = ref(false)
const moreMenuOpen = ref(false)

const meta = computed(() => getEntityMeta(props.entity?.entityType))

/** 状态映射：真实业务枚举 → 可读文案；未知状态不得默认显示为「已发布」 */
const STATUS_LABELS = {
  published: '已发布',
  draft: '草稿',
  pending: '待审核',
  pending_review: '待审核',
  reviewing: '审核中',
  rejected: '已驳回',
  archived: '已归档',
  offline: '已下线',
  disabled: '已停用',
}
const statusInfo = computed(() => {
  const raw = String(props.entity?.status || '').trim()
  if (!raw) return { label: '未知状态', raw: '', known: false }
  const label = STATUS_LABELS[raw]
  return label ? { label, raw, known: true } : { label: '未知状态', raw, known: false }
})

const neighborCountTotal = computed(() => {
  const counts = props.detail?.neighborCounts || {}
  return Object.values(counts).reduce((sum, v) => sum + Number(v || 0), 0)
})

const summaryLimit = 90
const summaryText = computed(() => String(props.entity?.summary || '').trim())
const summaryShort = computed(() => {
  const chars = Array.from(summaryText.value)
  if (chars.length <= summaryLimit) return summaryText.value
  return `${chars.slice(0, summaryLimit).join('')}…`
})
const summaryOverflow = computed(() => Array.from(summaryText.value).length > summaryLimit)

const fullTitle = computed(() => String(props.entity?.label || ''))

const canBusinessActions = computed(() => ['achievement', 'demand', 'institution'].includes(props.entity?.entityType))
const canMatchActions = computed(() => ['achievement', 'demand'].includes(props.entity?.entityType))

function toggleMoreMenu(event) {
  event?.stopPropagation?.()
  moreMenuOpen.value = !moreMenuOpen.value
}

function runMore(action) {
  moreMenuOpen.value = false
  emit(action, props.entity)
}
</script>

<template>
  <div class="kg-panel-body" @click="moreMenuOpen = false">
    <div v-if="loading" class="kg-panel-loading">正在加载实体详情...</div>
    <template v-else-if="entity">
      <!-- 实体头部：类型 · 状态 / 标题 / 所属机构 -->
      <header class="kg-entity-hero">
        <span class="kg-entity-badge" :style="{ backgroundColor: meta.fillSoft, color: meta.stroke }">
          {{ meta.shortLabel }}
        </span>
        <div class="kg-entity-headline">
          <p class="kg-entity-status">
            {{ meta.label }} ·
            <span :class="['kg-status-chip', { unknown: !statusInfo.known }]">{{ statusInfo.label }}</span>
            <span v-if="!statusInfo.known && statusInfo.raw" class="kg-status-raw">{{ statusInfo.raw }}</span>
          </p>
          <h4 class="kg-entity-title" :title="fullTitle">{{ fullTitle }}</h4>
          <p v-if="entity.orgName" class="kg-entity-org">{{ entity.orgName }}</p>
        </div>
      </header>

      <!-- 概览指标 -->
      <div class="kg-metric-row">
        <div class="kg-metric">
          <span class="kg-metric-value">{{ neighborCountTotal }}</span>
          <span class="kg-metric-key">关联实体</span>
        </div>
        <div class="kg-metric" title="结构中心性：反映该实体在当前图谱连接结构中的重要程度（非成果质量或成交概率评分）">
          <span class="kg-metric-value">{{ Number(entity.importance || 0).toFixed(3) }}</span>
          <span class="kg-metric-key">结构中心性 ⓘ</span>
        </div>
      </div>

      <!-- 概要：默认合理长度，可展开全文（侧栏内滚动） -->
      <section v-if="summaryText" class="kg-section">
        <h5>概要</h5>
        <p :class="['kg-summary', { expanded: summaryExpanded }]">
          {{ summaryExpanded ? summaryText : summaryShort }}
        </p>
        <button
          v-if="summaryOverflow"
          type="button"
          class="kg-inline-btn"
          @click="summaryExpanded = !summaryExpanded"
        >
          {{ summaryExpanded ? '收起' : '展开全文' }}
        </button>
      </section>

      <!-- 关联分布 -->
      <section v-if="detail?.neighborCounts" class="kg-section">
        <h5>关联分布</h5>
        <ul class="kg-stat-list">
          <li v-for="(cnt, type) in detail.neighborCounts" :key="type">
            <span>{{ getEntityMeta(type).label }}</span>
            <strong>{{ cnt }}</strong>
          </li>
        </ul>
      </section>

      <!-- 关系可信度 -->
      <section v-if="detail?.sourceCounts" class="kg-section">
        <h5>关系可信度</h5>
        <ul class="kg-stat-list">
          <li><span>已核验事实</span><strong>{{ detail.sourceCounts.confirmed_fact || 0 }}</strong></li>
          <li><span>规则推断</span><strong>{{ detail.sourceCounts.rule_inferred || 0 }}</strong></li>
          <li><span>AI 建议（待核验）</span><strong>{{ detail.sourceCounts.ai_suggested || 0 }}</strong></li>
        </ul>
      </section>

      <!-- 技术信息：内部技术 ID 弱化展示 -->
      <section class="kg-section kg-tech-info">
        <h5>技术信息</h5>
        <p class="kg-tech-id">{{ entity.entityType }}#{{ entity.entityId }}</p>
      </section>

      <!-- 操作区：主要操作优先，低频操作收纳到「更多操作」 -->
      <div class="kg-panel-actions">
        <button type="button" class="primary-btn" @click="emit('expandNeighbors', entity)">展开关联</button>
        <button type="button" class="default-btn" @click="emit('openAiAnalyze', entity)">AI 关联分析</button>
        <div class="kg-more-wrap">
          <button type="button" class="default-btn" @click="toggleMoreMenu">更多操作 ▾</button>
          <div v-if="moreMenuOpen" class="kg-more-menu" role="menu">
            <button type="button" role="menuitem" @click="runMore('focusCenter')">设为探索中心</button>
            <button type="button" role="menuitem" @click="runMore('setPathStart')">设为路径起点</button>
            <button type="button" role="menuitem" @click="runMore('setPathEnd')">设为路径终点</button>
            <button v-if="canBusinessActions" type="button" role="menuitem" @click="runMore('openBusinessDetail')">查看业务档案</button>
            <button v-if="canMatchActions" type="button" role="menuitem" @click="runMore('triggerBidirectionalMatch')">发起双向匹配</button>
            <button v-if="canMatchActions" type="button" role="menuitem" @click="runMore('createTransferLead')">创建转化线索</button>
          </div>
        </div>
      </div>
    </template>
    <p v-else class="kg-panel-empty">点击画布中的任意节点，查看真实业务详情与关联分布。</p>
  </div>
</template>

<style scoped>
.kg-panel-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  font-size: 13px;
}

.kg-panel-loading,
.kg-panel-empty {
  color: var(--admin-muted);
  line-height: 1.6;
}

.kg-entity-hero {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.kg-entity-badge {
  flex: 0 0 auto;
  padding: 4px 8px;
  border-radius: 8px;
  font-size: 11px;
  font-weight: 700;
}

.kg-entity-headline {
  min-width: 0;
}

.kg-entity-status {
  margin: 0 0 2px;
  color: var(--admin-muted);
  font-size: 12px;
}

.kg-status-chip {
  padding: 1px 7px;
  border-radius: 999px;
  background: #e8f5ee;
  color: #166443;
  font-size: 11px;
  font-weight: 600;
}

.kg-status-chip.unknown {
  background: #f1f5f9;
  color: #64748b;
}

.kg-status-raw {
  margin-left: 4px;
  color: #94a3b8;
  font-size: 11px;
}

.kg-entity-title {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  color: var(--admin-ink);
  font-size: 15px;
  line-height: 1.45;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.kg-entity-org {
  margin: 4px 0 0;
  color: var(--admin-muted);
  font-size: 12px;
}

.kg-metric-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.kg-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f5f9ff;
}

.kg-metric-value {
  color: var(--admin-ink);
  font-size: 18px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.kg-metric-key {
  color: var(--admin-muted);
  font-size: 11px;
}

.kg-section h5 {
  margin: 0 0 6px;
  color: var(--admin-ink);
  font-size: 13px;
}

.kg-summary {
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
  color: #334155;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.kg-summary.expanded {
  max-height: 220px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.kg-inline-btn {
  margin-top: 4px;
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: #0868f5;
  font-size: 12px;
  cursor: pointer;
}

.kg-stat-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 6px;
}

.kg-stat-list li {
  display: flex;
  justify-content: space-between;
  padding: 6px 10px;
  border-radius: 8px;
  background: #f8fbff;
}

.kg-tech-info .kg-tech-id {
  margin: 0;
  color: #94a3b8;
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.kg-panel-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 2px;
}

.kg-panel-actions button {
  height: 36px;
  font-size: 13px;
}

.kg-more-wrap {
  position: relative;
  grid-column: 1 / -1;
}

.kg-more-wrap > button {
  width: 100%;
}

.kg-more-menu {
  position: absolute;
  bottom: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 25;
  display: flex;
  flex-direction: column;
  padding: 6px;
  border: 1px solid #c9ddf8;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 12px 28px rgba(16, 29, 59, 0.16);
}

.kg-more-menu button {
  height: 32px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-ink);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}

.kg-more-menu button:hover {
  background: #eef5ff;
  color: #0868f5;
}
</style>
