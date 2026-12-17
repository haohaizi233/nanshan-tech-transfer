<script setup>
/**
 * 配置发布：发布预览（生产 → 草稿 Diff）+ 发布 / 回滚 + 实例同步进度 + 版本历史。
 * Diff 只展示业务语义变化；密钥信息不进入 Diff（只出现「密钥组合 N 把」与增减数量）。
 */
import { ref } from 'vue'

const props = defineProps({
  diff: { type: Object, required: true },
  activeVersion: { type: [Number, String], default: null },
  revision: { type: [Number, String], default: 0 },
  versions: { type: Array, default: () => [] },
  instances: { type: Array, default: () => [] },
  online: { type: Array, default: () => [] },
  applied: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  canPublish: { type: Boolean, default: false },
  canRollback: { type: Boolean, default: false },
  canHealth: { type: Boolean, default: true },
})

const emit = defineEmits(['publish', 'rollback'])
const previewOpen = ref(false)

function formatTime(value) {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return String(value)
  }
}
</script>

<template>
  <section class="panel ai-publish-panel">
    <div class="ai-panel-head">
      <h2>配置发布</h2>
      <div class="ai-row-ops">
        <button class="default-btn" :disabled="!diff.hasChanges" @click="previewOpen = !previewOpen">
          {{ previewOpen ? '收起发布预览' : `发布预览（${diff.summaryLines.length} 项变更）` }}
        </button>
        <button v-if="canPublish" class="primary-btn" :disabled="busy || !diff.hasChanges" @click="emit('publish')">
          验证并发布
        </button>
      </div>
    </div>
    <p class="ai-publish-panel__meta">
      线上版本 {{ activeVersion ?? '尚未发布' }} · 草稿修订 {{ revision }}
      <span v-if="!diff.hasChanges" class="muted"> · 草稿与线上一致</span>
      <span v-else class="ai-publish-panel__pending"> · {{ diff.summaryLines.length }} 项待发布变更</span>
    </p>

    <div v-if="previewOpen" class="ai-diff" aria-label="发布预览">
      <p v-if="!diff.baseline" class="muted">当前尚未发布任何配置；以下为首次发布内容。</p>
      <ul class="ai-diff__list">
        <li v-for="(line, index) in diff.summaryLines" :key="index">
          <span class="ai-diff__marker" aria-hidden="true"></span>{{ line }}
        </li>
      </ul>
    </div>

    <template v-if="canHealth">
      <p v-if="!online.length" class="muted">暂无在线实例上报</p>
      <p v-else class="ai-publish-panel__sync">
        {{ applied.length }} / {{ online.length }} 个在线实例已生效
        <span v-if="online.some(row => row.last_error)"> · 部分实例加载异常</span>
        <span v-else-if="applied.length === online.length" class="ai-publish-panel__ok"> · 全部已同步</span>
      </p>
      <details v-if="instances.length">
        <summary>运行实例详情</summary>
        <ul class="ai-instance-list">
          <li v-for="row in instances" :key="row.id">
            {{ row.role }} · PID {{ row.pid }} ·
            {{ row.online ? (row.last_error ? '加载异常' : `版本 ${row.applied_version ?? '等待同步'}`) : '离线' }}
          </li>
        </ul>
      </details>
    </template>

    <details v-if="versions.length">
      <summary>发布历史</summary>
      <ul class="ai-version-list">
        <li v-for="version in versions" :key="version.id">
          <span>版本 {{ version.id }} · {{ formatTime(version.published_at) }}</span>
          <button v-if="canRollback && version.id !== activeVersion" class="link-btn" :disabled="busy"
            @click="emit('rollback', version)">回滚至此版本</button>
          <span v-else-if="version.id === activeVersion" class="muted">当前生效</span>
        </li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
.ai-publish-panel { display: grid; gap: var(--admin-space-3); }
.ai-panel-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--admin-space-2); }
.ai-panel-head h2 { margin: 0; font-size: 17px; }
.ai-row-ops { display: inline-flex; gap: var(--admin-space-2); }
.ai-publish-panel__meta { margin: 0; font-size: 13px; }
.ai-publish-panel__pending { color: var(--admin-warning-solid); }
.ai-publish-panel__ok { color: var(--admin-success-solid); }
.ai-publish-panel__sync { margin: 0; font-size: 13px; }
.ai-diff {
  border: 1px solid var(--admin-border); border-radius: 10px; padding: var(--admin-space-3);
  background: var(--admin-surface-muted);
}
.ai-diff__list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--admin-space-1); font-size: 13px; }
.ai-diff__list li { display: flex; align-items: baseline; gap: var(--admin-space-2); }
.ai-diff__marker {
  width: 6px; height: 6px; border-radius: 50%; background: var(--admin-primary-solid); flex: none; transform: translateY(-1px);
}
.ai-instance-list, .ai-version-list { list-style: none; margin: var(--admin-space-2) 0 0; padding: 0; display: grid; gap: var(--admin-space-1); font-size: 13px; }
.ai-version-list li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--admin-space-2); }
.muted { color: var(--admin-muted); }
summary { cursor: pointer; font-size: 13px; color: var(--admin-muted); }
.link-btn { color: var(--admin-primary-solid); border: 0; background: transparent; cursor: pointer; padding: 2px 4px; font-size: 12px; }
.link-btn:disabled { opacity: .5; cursor: default; }
</style>
