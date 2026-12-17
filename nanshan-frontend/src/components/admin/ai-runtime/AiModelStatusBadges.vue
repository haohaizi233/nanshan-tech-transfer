<script setup>
/**
 * 模型三维状态徽标组：配置状态 / 验证状态 / 实际运行状态。
 * 三者语义互不替代：
 *   配置状态 —— 草稿与生产配置的关系（尚未发布 / 线上使用中 / 有待发布修改 / 已停用 / 待发布停用）
 *   验证状态 —— 连接检测结论（连接检测通过 ≠ 当前生产服务正常）
 *   运行状态 —— 实时采集（尚未采集时不冒充正常）
 */
import { computed } from 'vue'
import AiStatusChip from './AiStatusChip.vue'

const props = defineProps({
  status: { type: Object, required: true },
})

const dimensions = computed(() => [
  { key: 'config', label: '配置', value: props.status.config },
  { key: 'verify', label: '检测', value: props.status.verify },
  { key: 'runtime', label: '运行', value: props.status.runtime },
])
</script>

<template>
  <div class="ai-model-status" role="group" aria-label="模型状态">
    <span v-for="dimension in dimensions" :key="dimension.key" class="ai-model-status__item">
      <span class="ai-model-status__name">{{ dimension.label }}</span>
      <AiStatusChip
        :label="dimension.value.label"
        :tone="dimension.value.tone"
        :title="`${dimension.label}状态：${dimension.value.label}`"
      />
    </span>
  </div>
</template>

<style scoped>
.ai-model-status {
  display: flex;
  flex-wrap: wrap;
  gap: var(--admin-space-2);
}

.ai-model-status__item {
  display: inline-flex;
  align-items: center;
  gap: var(--admin-space-1);
  font-size: 12px;
}

.ai-model-status__name {
  color: var(--admin-muted);
}
</style>
