<script setup>
import { computed } from 'vue'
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

const meta = computed(() => getEntityMeta(props.entity?.entityType))
const neighborCountTotal = computed(() => {
  const counts = props.detail?.neighborCounts || {}
  return Object.values(counts).reduce((sum, v) => sum + Number(v || 0), 0)
})
</script>

<template>
  <div class="kg-panel-body">
    <div v-if="loading" class="kg-panel-loading">正在加载实体详情...</div>
    <template v-else-if="entity">
      <div class="kg-entity-hero">
        <span class="kg-entity-badge" :style="{ backgroundColor: meta.fillSoft, color: meta.stroke }">
          {{ meta.shortLabel }}
        </span>
        <div>
          <h4>{{ entity.label }}</h4>
          <small>{{ entity.entityType }}#{{ entity.entityId }}</small>
        </div>
      </div>

      <dl class="kg-kv-list">
        <div>
          <dt>可见状态</dt>
          <dd><span class="kg-status-dot"></span>{{ entity.status || '公开' }}</dd>
        </div>
        <div v-if="entity.orgName">
          <dt>所属机构</dt>
          <dd>{{ entity.orgName }}</dd>
        </div>
        <div>
          <dt>图谱度数</dt>
          <dd>{{ entity.degree ?? 0 }} 条可见关联</dd>
        </div>
        <div v-if="entity.importance !== undefined">
          <dt>结构中心性</dt>
          <dd>{{ Number(entity.importance || 0).toFixed(3) }}</dd>
        </div>
      </dl>

      <p v-if="entity.summary" class="kg-summary">{{ entity.summary }}</p>

      <div v-if="detail" class="kg-section">
        <h5>关联实体（{{ neighborCountTotal }}）</h5>
        <ul class="kg-stat-list">
          <li v-for="(cnt, type) in detail.neighborCounts" :key="type">
            <span>{{ getEntityMeta(type).label }}</span>
            <strong>{{ cnt }}</strong>
          </li>
        </ul>
      </div>

      <div v-if="detail?.sourceCounts" class="kg-section">
        <h5>关系来源与状态</h5>
        <ul class="kg-stat-list">
          <li><span>已核验事实</span><strong>{{ detail.sourceCounts.confirmed_fact || 0 }}</strong></li>
          <li><span>规则推断</span><strong>{{ detail.sourceCounts.rule_inferred || 0 }}</strong></li>
          <li><span>AI 建议（待核验）</span><strong>{{ detail.sourceCounts.ai_suggested || 0 }}</strong></li>
        </ul>
      </div>

      <div class="kg-panel-actions">
        <button type="button" class="primary-btn" @click="emit('expandNeighbors', entity)">展开一跳关联</button>
        <button type="button" class="default-btn" @click="emit('focusCenter', entity)">设为探索中心</button>
        <button type="button" class="default-btn" @click="emit('setPathStart', entity)">设为路径起点</button>
        <button type="button" class="default-btn" @click="emit('setPathEnd', entity)">设为路径终点</button>
        <button type="button" class="default-btn" @click="emit('openAiAnalyze', entity)">AI 关联分析</button>
        <button
          v-if="['achievement', 'demand', 'institution'].includes(entity.entityType)"
          type="button"
          class="default-btn"
          @click="emit('openBusinessDetail', entity)"
        >
          查看业务档案
        </button>
        <button
          v-if="['achievement', 'demand'].includes(entity.entityType)"
          type="button"
          class="default-btn"
          @click="emit('triggerBidirectionalMatch', entity)"
        >
          发起双向匹配
        </button>
        <button
          v-if="['achievement', 'demand'].includes(entity.entityType)"
          type="button"
          class="default-btn"
          @click="emit('createTransferLead', entity)"
        >
          创建转化线索
        </button>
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

.kg-entity-hero h4 {
  margin: 0;
  color: var(--admin-ink);
  font-size: 15px;
  line-height: 1.4;
}

.kg-entity-hero small {
  color: var(--admin-muted);
  font-size: 12px;
}

.kg-entity-badge {
  flex: 0 0 auto;
  padding: 4px 8px;
  border-radius: 8px;
  font-size: 11px;
  font-weight: 700;
}

.kg-kv-list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f5f9ff;
}

.kg-kv-list > div {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.kg-kv-list dt {
  color: var(--admin-muted);
}

.kg-kv-list dd {
  margin: 0;
  color: var(--admin-ink);
  font-weight: 600;
  text-align: right;
}

.kg-status-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 5px;
  border-radius: 999px;
  background: #10b981;
}

.kg-summary {
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
  color: #334155;
  line-height: 1.6;
}

.kg-section h5 {
  margin: 0 0 6px;
  color: var(--admin-ink);
  font-size: 13px;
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

.kg-panel-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.kg-panel-actions button {
  padding: 7px 10px;
  font-size: 12px;
}

.kg-panel-actions button:first-child {
  grid-column: 1 / -1;
}
</style>
