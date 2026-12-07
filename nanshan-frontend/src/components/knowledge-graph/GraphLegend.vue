<script setup>
import { ENTITY_REGISTRY } from '../../utils/knowledge-graph/graphConstants'

defineProps({
  nodeCount: { type: Number, default: 0 },
  edgeCount: { type: Number, default: 0 },
  truncated: { type: Boolean, default: false },
})

const legendEntities = [
  ENTITY_REGISTRY.achievement,
  ENTITY_REGISTRY.demand,
  ENTITY_REGISTRY.institution,
  ENTITY_REGISTRY.inventor,
  ENTITY_REGISTRY.technology,
]
</script>

<template>
  <footer class="kg-legend">
    <div class="kg-legend-group">
      <span class="kg-legend-title">图例：</span>
      <span v-for="item in legendEntities" :key="item.type" class="kg-legend-item">
        <i class="kg-dot" :style="{ backgroundColor: item.color }"></i>
        {{ item.shortLabel }}
      </span>
    </div>
    <div class="kg-legend-group">
      <span class="kg-legend-title">关系：</span>
      <span class="kg-legend-item"><i class="kg-line solid"></i>已核验事实</span>
      <span class="kg-legend-item"><i class="kg-line dashed"></i>规则推断</span>
      <span class="kg-legend-item"><i class="kg-line ai"></i>AI 建议</span>
    </div>
    <div class="kg-legend-meta">
      <span>当前画布：{{ nodeCount }} 节点 / {{ edgeCount }} 关系</span>
      <span v-if="truncated" class="kg-truncated-tag">已按安全预算截断</span>
    </div>
  </footer>
</template>

<style scoped>
.kg-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 18px;
  padding: 10px 16px;
  border-top: 1px solid var(--admin-border);
  background: #f7faff;
  font-size: 12px;
  color: var(--admin-muted);
}

.kg-legend-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.kg-legend-title {
  font-weight: 600;
  color: var(--admin-ink);
}

.kg-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.kg-dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 999px;
}

.kg-line {
  display: inline-block;
  width: 18px;
  height: 0;
  border-top: 2px solid #7a96c4;
}

.kg-line.dashed {
  border-top-style: dashed;
  border-top-color: #5c85d6;
}

.kg-line.ai {
  border-top-style: dotted;
  border-top-color: #f59e0b;
}

.kg-legend-meta {
  display: flex;
  align-items: center;
  gap: 8px;
}

.kg-truncated-tag {
  padding: 2px 8px;
  border-radius: 999px;
  background: #fef3c7;
  color: #b45309;
  font-weight: 600;
}
</style>
