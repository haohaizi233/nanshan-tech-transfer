<script setup>
defineProps({
  hasError: { type: Boolean, default: false },
  errorMsg: { type: String, default: '' },
})

const emit = defineEmits(['searchDefault', 'buildGraph'])
</script>

<template>
  <div class="kg-empty-state">
    <div class="kg-empty-icon">◈</div>
    <h3 v-if="hasError">图谱加载失败</h3>
    <h3 v-else>探索科技成果与技术需求关系网络</h3>
    <p v-if="hasError" class="kg-empty-err">{{ errorMsg }}</p>
    <p v-else>请在上方搜索或选择真实成果、需求或机构实体，系统将从 PostgreSQL 实时构建有界多跳图谱。</p>
    <div class="kg-empty-actions">
      <button type="button" class="primary-btn" @click="emit('searchDefault')">搜索已发布成果</button>
      <button type="button" class="default-btn" @click="emit('buildGraph')">同步构建图谱</button>
    </div>
  </div>
</template>

<style scoped>
.kg-empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  height: 100%;
  padding: 32px;
  text-align: center;
}

.kg-empty-icon {
  display: grid;
  place-items: center;
  width: 54px;
  height: 54px;
  border-radius: 16px;
  background: #e8f1ff;
  color: #0868f5;
  font-size: 24px;
}

.kg-empty-state h3 {
  margin: 0;
  color: var(--admin-ink);
  font-size: 16px;
}

.kg-empty-state p {
  max-width: 440px;
  margin: 0;
  color: var(--admin-muted);
  font-size: 13px;
  line-height: 1.6;
}

.kg-empty-err {
  color: #b91c1c !important;
}

.kg-empty-actions {
  display: flex;
  gap: 10px;
  margin-top: 6px;
}

.kg-empty-actions button {
  padding: 8px 16px;
  font-size: 13px;
}
</style>
