<script setup>
import { EDGE_SOURCE_META } from '../../utils/knowledge-graph/graphConstants'

defineProps({
  edges: { type: Array, default: () => [] },
  statusFilter: { type: String, default: 'pending' },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['update:statusFilter', 'refresh', 'reviewEdge', 'revokeEdge', 'inspectEntity'])
</script>

<template>
  <section class="panel kg-gov-card">
    <div class="kg-gov-head">
      <div>
        <h3>关系边治理与 AI 建议审核</h3>
        <p>审核通过的 AI 建议边可进入图谱探索与混合召回，已撤销关系自动隔离。</p>
      </div>
      <div class="kg-gov-controls">
        <select
          :value="statusFilter"
          class="kg-select"
          @change="emit('update:statusFilter', $event.target.value)"
        >
          <option value="">全部状态</option>
          <option value="pending">待审核（AI建议）</option>
          <option value="approved">已生效</option>
          <option value="rejected">已驳回/撤销</option>
        </select>
        <button type="button" class="default-btn" :disabled="loading" @click="emit('refresh')">刷新</button>
      </div>
    </div>

    <div v-if="edges.length" class="table-wrapper">
      <table class="data-table">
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
            <td>
              <button
                type="button"
                class="kg-link-btn"
                @click="emit('inspectEntity', { entityType: e.srcType, entityId: e.srcId })"
              >
                {{ e.srcType }}#{{ e.srcId }}
              </button>
              <span class="kg-rel-arrow"> —[{{ e.relationType }}]→ </span>
              <button
                type="button"
                class="kg-link-btn"
                @click="emit('inspectEntity', { entityType: e.dstType, entityId: e.dstId })"
              >
                {{ e.dstType }}#{{ e.dstId }}
              </button>
            </td>
            <td>{{ EDGE_SOURCE_META[e.relationSource]?.label || e.relationSource }}</td>
            <td>{{ Number(e.confidence ?? 1).toFixed(2) }}</td>
            <td>
              <span :class="['kg-rev-pill', e.reviewStatus]">{{ e.reviewStatus }}</span>
            </td>
            <td class="kg-gov-actions">
              <button v-if="e.reviewStatus === 'pending'" type="button" class="primary-btn" @click="emit('reviewEdge', e.id, 'approved')">通过</button>
              <button v-if="e.reviewStatus === 'pending'" type="button" class="default-btn" @click="emit('reviewEdge', e.id, 'rejected')">驳回</button>
              <button v-if="e.reviewStatus === 'approved'" type="button" class="default-btn" @click="emit('revokeEdge', e.id)">撤销</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="kg-empty-tip">当前筛选条件下暂无图谱关系边。</p>
  </section>
</template>

<style scoped>
.kg-gov-card {
  padding: 18px 20px;
}

.kg-gov-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}

.kg-gov-head h3 {
  margin: 0;
  color: var(--admin-ink);
  font-size: 16px;
}

.kg-gov-head p {
  margin: 4px 0 0;
  color: var(--admin-muted);
  font-size: 12px;
}

.kg-gov-controls {
  display: flex;
  gap: 8px;
}

.kg-select {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
}

.kg-gov-controls button {
  padding: 0 14px;
  height: 34px;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.data-table th,
.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--admin-border);
  text-align: left;
}

.kg-link-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: #0868f5;
  font-weight: 600;
  cursor: pointer;
}

.kg-rel-arrow {
  color: var(--admin-muted);
}

.kg-rev-pill {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.kg-rev-pill.pending {
  background: #fef3c7;
  color: #b45309;
}

.kg-rev-pill.approved {
  background: #dcfce7;
  color: #15803d;
}

.kg-rev-pill.rejected {
  background: #fee2e2;
  color: #b91c1c;
}

.kg-gov-actions {
  display: flex;
  gap: 6px;
}

.kg-gov-actions button {
  padding: 5px 10px;
  font-size: 12px;
}

.kg-empty-tip {
  color: var(--admin-muted);
  font-size: 13px;
}
</style>
