<script setup>
/** 发布记录独立视图（Batch A 骨架，Batch E 深化 Diff/发布确认/实例同步/回滚）。 */
import { computed } from 'vue'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'

const { config, publish, canPublish } = useAiManagementContext()
const versions = computed(() => publish.versions.value || [])
const instances = computed(() => publish.instances.value || [])
const online = computed(() => publish.online.value || [])
const applied = computed(() => publish.applied.value || [])
const diff = computed(() => config.diff.value || { hasChanges: false, summaryLines: [] })
const formatTime = (value) => value ? new Date(value).toLocaleString() : '—'
</script>

<template>
  <section class="ai-card">
    <div class="ai-card__head">
      <div><h2 class="ai-card__title">配置发布</h2><p class="ai-card__hint">线上版本 {{ config.activeVersion.value ?? '尚未发布' }} · 草稿修订 {{ config.revision.value }}</p></div>
      <button v-if="canPublish && diff.hasChanges" class="aim-btn aim-btn--primary" @click="publish.publishDraft()">验证并发布</button>
    </div>
    <div v-if="diff.hasChanges" class="ai-feedback ai-feedback--info" role="status">
      {{ diff.summaryLines.length }} 项待发布变更；发布后所有在线实例热加载生效。
    </div>
    <div v-else class="ai-empty">草稿与线上一致，暂无待发布变更。</div>
  </section>

  <section class="ai-card">
    <div class="ai-card__head"><h2 class="ai-card__title">实例同步</h2></div>
    <p v-if="!online.length" class="ai-card__hint">暂无在线实例上报。</p>
    <p v-else class="ai-card__hint">{{ applied.length }} / {{ online.length }} 个在线实例已生效</p>
    <ul v-if="instances.length" style="list-style:none;margin:8px 0 0;padding:0;font-size:13px;display:grid;gap:4px">
      <li v-for="row in instances" :key="row.id">{{ row.role }} · PID {{ row.pid }} · {{ row.online ? (row.last_error ? '加载异常' : `版本 ${row.applied_version ?? '等待同步'}`) : '离线' }}</li>
    </ul>
  </section>

  <section class="ai-card">
    <div class="ai-card__head"><h2 class="ai-card__title">发布历史</h2></div>
    <div class="ai-table-wrap">
      <table class="ai-table">
        <thead><tr><th>版本</th><th>发布时间</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="version in versions" :key="version.id">
            <td class="ai-table__num">{{ version.id }}</td>
            <td>{{ formatTime(version.published_at) }}</td>
            <td>{{ version.id === config.activeVersion.value ? '当前生效' : '历史版本' }}</td>
          </tr>
          <tr v-if="!versions.length"><td colspan="3"><div class="ai-empty">暂无发布记录。</div></td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
