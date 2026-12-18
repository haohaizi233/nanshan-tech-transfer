<script setup>
/** 业务策略独立视图（Batch A 骨架，Batch D 深化调用链/排序/高级参数）。 */
import { computed } from 'vue'
import { canAdmin } from '../../../utils/adminAccess'
import { useAiManagementContext } from '../../../composables/ai-runtime/useAiManagementContext'
import { useAiRouting } from '../../../composables/ai-runtime/useAiRouting'

const { config, actions } = useAiManagementContext()
const routing = useAiRouting({ config, actions })
const canRoute = computed(() => canAdmin('ai.routing.manage'))
const scenes = computed(() => config.scenes.value || [])
const routeFor = (code) => routing.routing.value.find((r) => r.scene === code)
const nameOf = (id) => config.modelNameById(id)
</script>

<template>
  <section v-if="!canRoute" class="ai-feedback ai-feedback--restricted" role="status">当前账号无权查看或编辑业务策略。</section>
  <section v-else class="ai-card">
    <div class="ai-card__head"><div><h2 class="ai-card__title">业务策略</h2><p class="ai-card__hint">调用顺序表示配置优先级，不代表实时请求已实际经过这些节点。</p></div></div>
    <div class="ai-table-wrap">
      <table class="ai-table">
        <thead><tr><th>业务场景</th><th>模型调用顺序</th><th>容灾</th><th>配置状态</th></tr></thead>
        <tbody>
          <tr v-for="scene in scenes" :key="scene.code">
            <td><span class="ai-table__name">{{ scene.label }}</span><span class="ai-table__sub">{{ scene.code }}{{ scene.internalOnly ? ' · 仅企业内部服务' : '' }}</span></td>
            <td>
              <span v-if="!routeFor(scene.code)?.targets?.length" class="ai-status ai-status--neutral">尚未分配模型</span>
              <span v-else v-for="(id, index) in routeFor(scene.code).targets" :key="id" class="ai-status ai-status--neutral" style="margin-right:8px">
                {{ index === 0 ? '首选' : `备用 ${index}` }} · {{ nameOf(id) }}
              </span>
            </td>
            <td>{{ routeFor(scene.code)?.automatic_failover ? '自动切换' : '不自动切换' }}</td>
            <td>草稿</td>
          </tr>
          <tr v-if="!scenes.length"><td colspan="4"><div class="ai-empty">暂无业务场景配置。</div></td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
