<script setup>
import { EDGE_SOURCE_META } from '../../utils/knowledge-graph/graphConstants'

defineProps({
  edge: { type: Object, default: null },
})

const emit = defineEmits(['reviewEdge', 'revokeEdge'])
</script>

<template>
  <div v-if="edge" class="kg-edge-panel">
    <h4>关系边详情</h4>
    <p class="kg-edge-triple">
      {{ edge.source }} —[{{ edge.relationLabel || edge.relationType }}]→ {{ edge.target }}
    </p>
    <dl class="kg-edge-kv">
      <div>
        <dt>关系来源</dt>
        <dd>{{ EDGE_SOURCE_META[edge.relationSource]?.label || edge.relationSource }}</dd>
      </div>
      <div>
        <dt>审核状态</dt>
        <dd>{{ edge.reviewStatus }}</dd>
      </div>
      <div>
        <dt>置信度</dt>
        <dd>{{ Number(edge.confidence ?? 1).toFixed(2) }}</dd>
      </div>
      <div v-if="edge.evidenceNote">
        <dt>证据说明</dt>
        <dd>{{ edge.evidenceNote }}</dd>
      </div>
    </dl>
    <div v-if="edge.edgeId" class="kg-edge-actions">
      <button v-if="edge.reviewStatus === 'pending'" type="button" class="primary-btn" @click="emit('reviewEdge', edge.edgeId, 'approved')">
        审核通过
      </button>
      <button v-if="edge.reviewStatus === 'pending'" type="button" class="default-btn" @click="emit('reviewEdge', edge.edgeId, 'rejected')">
        驳回
      </button>
      <button v-if="edge.reviewStatus === 'approved'" type="button" class="default-btn" @click="emit('revokeEdge', edge.edgeId)">
        撤销关系
      </button>
    </div>
  </div>
</template>

<style scoped>
.kg-edge-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 13px;
}

.kg-edge-panel h4 {
  margin: 0;
  color: var(--admin-ink);
  font-size: 14px;
}

.kg-edge-triple {
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: #eef5ff;
  color: #164e9e;
  font-weight: 600;
  word-break: break-all;
}

.kg-edge-kv {
  display: grid;
  gap: 6px;
  margin: 0;
}

.kg-edge-kv > div {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.kg-edge-kv dt {
  color: var(--admin-muted);
}

.kg-edge-kv dd {
  margin: 0;
  color: var(--admin-ink);
  font-weight: 600;
}

.kg-edge-actions {
  display: flex;
  gap: 8px;
}

.kg-edge-actions button {
  flex: 1;
  padding: 7px 10px;
  font-size: 12px;
}
</style>
