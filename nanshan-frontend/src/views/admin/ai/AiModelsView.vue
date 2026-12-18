<script setup>
/**
 * 模型管理（Batch A 骨架，Batch B 深化：筛选/Drawer/状态映射）。
 * 数据全部来自共享 config（草稿），运行状态只来自 health 真实采集。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiModelRegistry } from '../../../composables/ai-runtime/useAiModelRegistry'
import { useAiRuntimeHealth } from '../../../composables/ai-runtime/useAiRuntimeHealth'

const { config, actions } = useAiManagementContext()
const canModelManage = computed(() => canAdmin('ai.model.manage'))
const canHealthRead = computed(() => canAdmin('ai.model.monitor') || canAdmin('ai.health.read'))
const registry = useAiModelRegistry({ config, actions })
const health = useAiRuntimeHealth({ config })

const filter = ref('')
const rows = computed(() => registry.models.value.filter((model) => {
  const q = filter.value.trim().toLowerCase()
  if (!q) return true
  const provider = config.draft.value.providers.find((p) => p.id === model.provider_id)
  return [model.name, model.upstream_id, model.provider_id, provider?.name]
    .some((v) => String(v || '').toLowerCase().includes(q))
}))
const providerName = (id) => config.draft.value.providers.find((p) => p.id === id)?.name || '未指定服务'
const statusOf = (model) => registry.modelStatus(model, (id) => health.rowFor(id))
const metrics = computed(() => ({
  models: registry.models.value.length,
  providers: config.draft.value.providers.length,
  healthy: canHealthRead.value ? registry.models.value.filter((m) => statusOf(m).runtime.key === 'healthy').length : null,
  version: config.activeVersion.value,
}))

onMounted(() => { if (canHealthRead.value) health.loadRealtime() })
onBeforeUnmount(() => health.dispose())
</script>

<template>
  <section class="ai-card">
    <div class="ai-card__head">
      <div>
        <h2 class="ai-card__title">模型管理</h2>
        <p class="ai-card__hint">当前为草稿配置；保存草稿不会立即影响线上服务。</p>
      </div>
      <RouterLink v-if="canModelManage" class="aim-btn aim-btn--primary" :to="{ name: 'ai-manage-models', query: { create: 1 } }">添加模型</RouterLink>
    </div>
    <div class="ai-metrics">
      <div class="ai-metric"><div class="ai-metric__label">已接入模型</div><div class="ai-metric__value">{{ metrics.models }}</div></div>
      <div class="ai-metric"><div class="ai-metric__label">服务连接</div><div class="ai-metric__value">{{ metrics.providers }}</div></div>
      <div class="ai-metric"><div class="ai-metric__label">运行正常</div><div class="ai-metric__value">{{ metrics.healthy ?? '无权查看' }}</div></div>
      <div class="ai-metric"><div class="ai-metric__label">当前线上版本</div><div class="ai-metric__value">{{ metrics.version ?? '—' }}</div></div>
    </div>
  </section>

  <section class="ai-card">
    <div class="ai-toolbar">
      <div class="ai-card__head" style="margin: 0">
        <h2 class="ai-card__title">模型列表</h2>
      </div>
      <div class="ai-toolbar__group">
        <input v-model="filter" type="search" aria-label="搜索模型" placeholder="搜索模型 / 服务 / 上游标识">
      </div>
    </div>
    <div class="ai-table-wrap">
      <table class="ai-table">
        <thead><tr><th>模型名称</th><th>服务来源</th><th>运行状态</th><th>配置状态</th><th>访问密钥</th><th style="text-align:right">操作</th></tr></thead>
        <tbody>
          <tr v-for="model in rows" :key="model.id">
            <td><span class="ai-table__name">{{ model.name }}</span><span class="ai-table__sub">{{ model.upstream_id }}</span></td>
            <td>{{ providerName(model.provider_id) }}</td>
            <td>
              <span class="ai-status" :class="`ai-status--${statusOf(model).runtime.tone}`">
                <span class="ai-status__dot" />{{ statusOf(model).runtime.label }}
              </span>
            </td>
            <td>{{ statusOf(model).config.label }}</td>
            <td class="ai-table__num">{{ model.credential_ids.length }} 把</td>
            <td><div class="ai-table__ops"><RouterLink class="aim-btn aim-btn--ghost aim-btn--sm" :to="{ name: 'ai-manage-models', query: { edit: model.id } }">编辑</RouterLink></div></td>
          </tr>
          <tr v-if="!rows.length"><td colspan="6"><div class="ai-empty"><span class="ai-empty__title">没有匹配的模型</span>调整搜索条件，或先添加服务连接与访问密钥。</div></td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
