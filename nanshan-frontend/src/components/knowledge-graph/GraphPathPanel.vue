<script setup>
defineProps({
  pathStart: { type: Object, default: null },
  pathEnd: { type: Object, default: null },
  mode: { type: String, default: 'bfs' },
  maxHops: { type: Number, default: 3 },
  pathResult: { type: Object, default: null },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['update:mode', 'update:maxHops', 'runPath', 'clearPath', 'highlightPath'])
</script>

<template>
  <div class="kg-path-panel">
    <div class="kg-path-endpoints">
      <div class="kg-ep">
        <span>起点</span>
        <strong>{{ pathStart ? `${pathStart.label} (${pathStart.entityType}#${pathStart.entityId})` : '右键节点设为起点' }}</strong>
      </div>
      <div class="kg-ep">
        <span>终点</span>
        <strong>{{ pathEnd ? `${pathEnd.label} (${pathEnd.entityType}#${pathEnd.entityId})` : '右键节点设为终点' }}</strong>
      </div>
    </div>

    <div class="kg-path-controls">
      <select :value="mode" class="kg-select" @change="emit('update:mode', $event.target.value)">
        <option value="bfs">最少跳数 (BFS)</option>
        <option value="dijkstra">可信加权 (Dijkstra)</option>
      </select>
      <select :value="maxHops" class="kg-select" @change="emit('update:maxHops', Number($event.target.value))">
        <option :value="2">最多 2 跳</option>
        <option :value="3">最多 3 跳</option>
        <option :value="4">最多 4 跳</option>
      </select>
      <button
        type="button"
        class="primary-btn"
        :disabled="loading || !pathStart || !pathEnd"
        @click="emit('runPath')"
      >
        查找路径
      </button>
      <button v-if="pathResult" type="button" class="default-btn" @click="emit('clearPath')">清除高亮</button>
    </div>

    <div v-if="pathResult" class="kg-path-result">
      <p v-if="!pathResult.found" class="kg-no-path">{{ pathResult.reason || '暂无合法关联路径' }}</p>
      <ul v-else class="kg-path-list">
        <li v-for="(p, idx) in pathResult.paths" :key="idx" @click="emit('highlightPath', p)">
          <div class="kg-path-meta">
            <strong>路径 #{{ idx + 1 }}（{{ p.hopCount }} 跳）</strong>
            <small>代价 {{ p.totalCost }}</small>
          </div>
          <div class="kg-path-steps">
            <span v-for="(e, eIdx) in p.edges" :key="e.id">
              {{ e.source }} —[{{ e.relationLabel || e.relationType }}]→ {{ e.target }}
              <template v-if="eIdx < p.edges.length - 1"> · </template>
            </span>
          </div>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.kg-path-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 13px;
}

.kg-path-endpoints {
  display: grid;
  gap: 6px;
}

.kg-ep {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 8px;
  background: #f5f9ff;
}

.kg-ep span {
  color: var(--admin-muted);
  flex: 0 0 auto;
}

.kg-ep strong {
  color: var(--admin-ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kg-path-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.kg-select {
  height: 32px;
  padding: 0 8px;
  border: 1px solid #cbdcf6;
  border-radius: 8px;
  background: #fff;
  font-size: 12px;
}

.kg-path-controls button {
  height: 32px;
  padding: 0 10px;
  font-size: 12px;
}

.kg-no-path {
  margin: 0;
  padding: 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
}

.kg-path-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}

.kg-path-list li {
  padding: 8px 10px;
  border: 1px solid #d5e4fb;
  border-radius: 8px;
  background: #f8fbff;
  cursor: pointer;
}

.kg-path-list li:hover {
  border-color: #0868f5;
}

.kg-path-meta {
  display: flex;
  justify-content: space-between;
  margin-bottom: 4px;
  color: #0868f5;
}

.kg-path-steps {
  color: var(--admin-ink);
  font-size: 12px;
  line-height: 1.5;
}
</style>
