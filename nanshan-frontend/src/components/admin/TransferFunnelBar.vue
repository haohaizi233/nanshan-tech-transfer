<script setup>
defineProps({
  funnel: {
    type: Object,
    default: null,
  },
  loading: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['refresh'])
</script>

<template>
  <div class="wb-card">
    <div class="wb-card-head">
      <h3>全链路转化漏斗</h3>
      <button type="button" :disabled="loading" @click="emit('refresh')">刷新</button>
    </div>
    <div v-if="funnel" class="wb-funnel">
      <div v-for="stage in funnel.stages" :key="stage" class="wb-funnel-item">
        <span class="wb-stage-name">{{ stage }}</span>
        <strong>{{ funnel.total?.[stage] ?? 0 }}</strong>
        <small>AI {{ funnel.aiAttributed?.[stage] ?? 0 }} / 自然 {{ funnel.organic?.[stage] ?? 0 }}</small>
      </div>
      <div v-if="funnel.attributionBreakdown" class="wb-rates">
        <span>AI 推荐归因：{{ funnel.attributionBreakdown.aiRecommendation ?? 0 }}</span>
        <span>双向匹配归因：{{ funnel.attributionBreakdown.bidirectionalMatch ?? 0 }}</span>
        <span>自然转化：{{ funnel.attributionBreakdown.organic ?? 0 }}</span>
        <span>人工创建：{{ funnel.attributionBreakdown.manual ?? 0 }}</span>
        <span>未核验：{{ funnel.attributionBreakdown.unverified ?? 0 }}</span>
      </div>
      <div class="wb-rates">
        <span>曝光→线索转化率：{{ ((funnel.rates?.exposureToLeadRate || 0) * 100).toFixed(2) }}%</span>
        <span>线索→成单率：{{ ((funnel.rates?.leadToWonRate || 0) * 100).toFixed(2) }}%</span>
        <span>AI 线索占比：{{ ((funnel.rates?.aiShareOfLeads || 0) * 100).toFixed(2) }}%</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.wb-card { background: #fff; padding: 16px; border-radius: 8px; border: 1px solid #e5e7eb; }
.wb-card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.wb-funnel { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
.wb-funnel-item { background: #f8fafc; padding: 12px; border-radius: 6px; display: flex; flex-direction: column; gap: 4px; }
.wb-stage-name { font-size: 12px; color: #64748b; text-transform: uppercase; }
.wb-rates { grid-column: 1 / -1; display: flex; gap: 18px; flex-wrap: wrap; font-size: 13px; color: #334155; padding-top: 8px; }
</style>
