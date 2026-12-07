<script setup>
import { ref } from 'vue'

defineProps({
  focusEntity: { type: Object, default: null },
  result: { type: Object, default: null },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['ask', 'cancel', 'highlightEvidence', 'submitSuggestedEdge'])

const queryInput = ref('')

const QUICK_PROMPTS = [
  '分析这个成果的技术关联',
  '哪些企业需求与该成果相关？',
  '这项技术有哪些潜在合作机构？',
  '分析该技术领域的供需缺口',
  '发现可能存在但尚未核验的关联关系',
]

function submitQuery(text) {
  const q = String(text ?? queryInput.value).trim()
  if (!q) return
  queryInput.value = q
  emit('ask', q)
}
</script>

<template>
  <div class="kg-ai-panel">
    <div class="kg-ai-target">
      <span>当前分析对象</span>
      <strong>{{ focusEntity ? `${focusEntity.label} (${focusEntity.entityType}#${focusEntity.entityId})` : '全平台公开图谱' }}</strong>
    </div>

    <div class="kg-ai-prompts">
      <button
        v-for="p in QUICK_PROMPTS"
        :key="p"
        type="button"
        class="kg-prompt-chip"
        :disabled="loading"
        @click="submitQuery(p)"
      >
        {{ p }}
      </button>
    </div>

    <div class="kg-ai-input-box">
      <textarea
        v-model="queryInput"
        rows="3"
        placeholder="输入自然语言问题，例如：分析该成果与哪些科研机构或企业需求关联..."
        @keyup.ctrl.enter="submitQuery()"
      ></textarea>
      <div class="kg-ai-input-actions">
        <button v-if="loading" type="button" class="default-btn" @click="emit('cancel')">取消分析</button>
        <button type="button" class="primary-btn" :disabled="loading || !queryInput.trim()" @click="submitQuery()">
          {{ loading ? '分析中...' : 'AI 分析' }}
        </button>
      </div>
    </div>

    <div v-if="result" class="kg-ai-result">
      <div class="kg-ai-intent-row">
        <span class="kg-intent-badge">{{ result.intent }}</span>
        <span v-if="result.degraded" class="kg-degraded-badge">降级摘要</span>
      </div>

      <p class="kg-ai-answer">{{ result.answer }}</p>

      <div v-if="result.limitations?.length" class="kg-ai-limits">
        <p v-for="(lim, i) in result.limitations" :key="i">⚠ {{ lim }}</p>
      </div>

      <div v-if="result.evidence?.length" class="kg-ai-section">
        <h5>关系证据链（{{ result.evidence.length }}）</h5>
        <ul class="kg-ev-list">
          <li v-for="ev in result.evidence" :key="ev.edgeId" @click="emit('highlightEvidence', ev)">
            <span class="kg-ev-src">{{ ev.sourceType }}</span>
            <span>{{ ev.note || ev.edgeId }}</span>
          </li>
        </ul>
      </div>

      <div v-if="result.suggestedRelations?.length" class="kg-ai-section">
        <h5>AI 建议潜在关系（待人工核验）</h5>
        <div v-for="(sr, idx) in result.suggestedRelations" :key="idx" class="kg-suggest-card">
          <p>{{ sr.srcType }}#{{ sr.srcId }} —[{{ sr.relationType }}]→ {{ sr.dstType }}#{{ sr.dstId }}</p>
          <small>{{ sr.reason }}（置信度 {{ sr.confidence }}）</small>
          <button type="button" class="default-btn" @click="emit('submitSuggestedEdge', sr)">
            提交待审核建议边
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.kg-ai-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-size: 13px;
}

.kg-ai-target {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #eff6ff;
}

.kg-ai-target span {
  color: var(--admin-muted);
  flex: 0 0 auto;
}

.kg-ai-target strong {
  color: #0868f5;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kg-ai-prompts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.kg-prompt-chip {
  padding: 5px 9px;
  border: 1px solid #cfe0fa;
  border-radius: 999px;
  background: #f8fbff;
  color: #1e40af;
  font-size: 11px;
  cursor: pointer;
}

.kg-prompt-chip:hover:not(:disabled) {
  background: #e8f1ff;
}

.kg-ai-input-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.kg-ai-input-box textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  resize: vertical;
  font-family: inherit;
  font-size: 12px;
}

.kg-ai-input-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.kg-ai-input-actions button {
  padding: 6px 14px;
  font-size: 12px;
}

.kg-ai-result {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 6px;
  border-top: 1px solid var(--admin-border);
}

.kg-ai-intent-row {
  display: flex;
  gap: 6px;
}

.kg-intent-badge {
  padding: 2px 8px;
  border-radius: 6px;
  background: #e8f1ff;
  color: #0868f5;
  font-size: 11px;
  font-weight: 700;
}

.kg-degraded-badge {
  padding: 2px 8px;
  border-radius: 6px;
  background: #fef3c7;
  color: #b45309;
  font-size: 11px;
  font-weight: 600;
}

.kg-ai-answer {
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fbff;
  color: var(--admin-ink);
  line-height: 1.6;
}

.kg-ai-limits p {
  margin: 0;
  padding: 6px 10px;
  border-radius: 8px;
  background: #fffbeb;
  color: #b45309;
  font-size: 12px;
}

.kg-ai-section h5 {
  margin: 0 0 6px;
  color: var(--admin-ink);
  font-size: 12px;
}

.kg-ev-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 5px;
}

.kg-ev-list li {
  display: flex;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 7px;
  background: #f5f9ff;
  font-size: 12px;
  cursor: pointer;
}

.kg-ev-list li:hover {
  background: #e8f1ff;
}

.kg-ev-src {
  flex: 0 0 auto;
  padding: 1px 5px;
  border-radius: 4px;
  background: #dbeafe;
  color: #1e40af;
  font-size: 10px;
}

.kg-suggest-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border: 1px dashed #f59e0b;
  border-radius: 8px;
  background: #fffbeb;
  margin-bottom: 6px;
}

.kg-suggest-card p {
  margin: 0;
  font-weight: 600;
  color: #92400e;
}

.kg-suggest-card small {
  color: #b45309;
}

.kg-suggest-card button {
  align-self: flex-start;
  margin-top: 4px;
  padding: 4px 10px;
  font-size: 11px;
}
</style>
