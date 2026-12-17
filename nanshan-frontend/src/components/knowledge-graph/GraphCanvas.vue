<script setup>
import { computed, ref, watch } from 'vue'
import { useGraphRenderer } from '../../composables/knowledge-graph/useGraphRenderer'
import GraphEmptyState from './GraphEmptyState.vue'

const props = defineProps({
  graphData: { type: Object, default: () => ({ nodes: [], edges: [] }) },
  interactionState: { type: Object, default: () => ({}) },
  focusNodeId: { type: String, default: null },
  loading: { type: Boolean, default: false },
  hasError: { type: Boolean, default: false },
  errorMsg: { type: String, default: '' },
  layoutType: { type: String, default: 'force' },
  isFullscreen: { type: Boolean, default: false },
})

const emit = defineEmits([
  'nodeClick',
  'nodeDblClick',
  'edgeClick',
  'canvasClick',
  'searchDefault',
  'buildGraph',
  'switchLayout',
  'contextAction',
])

const canvasEl = ref(null)
const minimapEl = ref(null)
const contextMenu = ref({ visible: false, x: 0, y: 0, nodeId: null })
const hoverName = ref('')

function findNodeLabel(id) {
  const node = (props.graphData?.nodes || []).find((n) => n.id === id)
  return node?.data?.label || node?.data?.name || String(id || '')
}

const renderer = useGraphRenderer(
  canvasEl,
  {
    onNodeClick: (id) => {
      contextMenu.value.visible = false
      emit('nodeClick', id)
    },
    onNodeDblClick: (id) => {
      contextMenu.value.visible = false
      emit('nodeDblClick', id)
    },
    onNodeHover: (id) => {
      // Hover 展示完整名称（超长名称仅在标签上截断）
      hoverName.value = findNodeLabel(id)
    },
    onNodeHoverEnd: () => {
      hoverName.value = ''
    },
    onNodeContextMenu: (id, evt) => {
      const rect = canvasEl.value?.getBoundingClientRect()
      const clientX = evt?.client?.x ?? evt?.canvas?.x ?? 120
      const clientY = evt?.client?.y ?? evt?.canvas?.y ?? 120
      contextMenu.value = {
        visible: true,
        x: Math.max(12, Math.min((rect?.width || 600) - 170, clientX)),
        y: Math.max(12, Math.min((rect?.height || 500) - 210, clientY)),
        nodeId: id,
      }
    },
    onEdgeClick: (id) => {
      contextMenu.value.visible = false
      emit('edgeClick', id)
    },
    onCanvasClick: () => {
      contextMenu.value.visible = false
      emit('canvasClick')
    },
  },
  { minimapContainerRef: minimapEl },
)

const zoomPercent = computed(() => Math.round((renderer.zoomLevel.value || 1) * 100))

watch(
  () => [props.graphData, props.focusNodeId],
  async ([data, center]) => {
    if (!data?.nodes?.length) return
    await renderer.setData(data, { centerId: center, relayout: true })
    renderer.applyInteractionState(props.interactionState)
  },
  { deep: false, flush: 'post' },
)

watch(
  () => props.interactionState,
  (state) => {
    renderer.applyInteractionState(state)
  },
  { deep: false, flush: 'post' },
)

watch(
  () => props.layoutType,
  async (lt) => {
    if (lt && lt !== renderer.currentLayout.value) {
      await renderer.switchLayout(lt, props.focusNodeId)
    }
  },
)

watch(
  () => props.isFullscreen,
  () => {
    // 全屏切换后按模式更新小地图尺寸（位置由外置容器 CSS 保证在真实画布右下角）
    renderer.syncMinimapSize()
  },
)

function triggerMenu(action) {
  const nid = contextMenu.value.nodeId
  contextMenu.value.visible = false
  if (nid) emit('contextAction', { action, nodeId: nid })
}

function focusCenter() {
  if (props.focusNodeId) renderer.focusNode(props.focusNodeId)
  else renderer.fitView()
}

defineExpose({
  fitView: () => renderer.fitView(),
  focusNode: (id) => renderer.focusNode(id),
  switchLayout: (lt) => renderer.switchLayout(lt, props.focusNodeId),
  noteResizeReason: (reason) => renderer.noteResizeReason(reason),
})
</script>

<template>
  <div :class="['kg-canvas-shell', { 'kg-canvas-shell--fullscreen': isFullscreen }]">
    <div ref="canvasEl" class="kg-g6-container"></div>

    <!-- 小地图：由外层容器定位在真实画布右下角，不随历史容器尺寸漂移。
         内层 div 交给 G6 minimap（G6 会给其容器注入 position: relative，
         故定位必须由不受 G6 改写的外层 holder 承担）。 -->
    <div v-show="graphData?.nodes?.length" class="kg-minimap-holder" aria-hidden="true">
      <div ref="minimapEl" class="kg-minimap-inner"></div>
    </div>

    <div v-if="!graphData?.nodes?.length" class="kg-overlay">
      <GraphEmptyState
        :has-error="hasError"
        :error-msg="errorMsg"
        @search-default="emit('searchDefault')"
        @build-graph="emit('buildGraph')"
      />
    </div>

    <div v-if="loading" class="kg-loading-pill">图谱计算中...</div>

    <!-- Hover 全名提示：节点标签超长截断时展示完整名称 -->
    <div v-if="hoverName" class="kg-hover-name" role="tooltip">{{ hoverName }}</div>

    <!-- 左下角画布控制器：放大 / 缩小 / 缩放比例 / 适应画布 / 聚焦探索中心 -->
    <div v-if="graphData?.nodes?.length" class="kg-zoom-dock" role="group" aria-label="画布控制">
      <button type="button" title="放大" aria-label="放大" @click="renderer.zoomIn()">
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M8 3v10M3 8h10" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/></svg>
      </button>
      <span class="kg-zoom-value" :title="`当前缩放 ${zoomPercent}%`">{{ zoomPercent }}%</span>
      <button type="button" title="缩小" aria-label="缩小" @click="renderer.zoomOut()">
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M3 8h10" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/></svg>
      </button>
      <button type="button" title="适应画布" aria-label="适应画布" @click="renderer.fitView()">
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M2 5V2h3M14 5V2h-3M2 11v3h3M14 11v3h-3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none"/></svg>
      </button>
      <button type="button" title="聚焦探索中心" aria-label="聚焦探索中心" @click="focusCenter()">
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="3" stroke="currentColor" stroke-width="1.6" fill="none"/><path d="M8 1.5v2.4M8 12.1v2.4M1.5 8h2.4M12.1 8h2.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>
      </button>
    </div>

    <!-- 右键节点菜单 -->
    <div
      v-if="contextMenu.visible"
      class="kg-ctx-menu"
      :style="{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }"
    >
      <button type="button" @click="triggerMenu('detail')">查看实体详情</button>
      <button type="button" @click="triggerMenu('center')">设为探索中心</button>
      <button type="button" @click="triggerMenu('expand')">展开一跳关联</button>
      <button type="button" @click="triggerMenu('pathStart')">设为路径起点</button>
      <button type="button" @click="triggerMenu('pathEnd')">设为路径终点</button>
      <button type="button" @click="triggerMenu('ai')">AI 分析此实体</button>
      <button type="button" @click="triggerMenu('hide')">隐藏此节点</button>
    </div>
  </div>
</template>

<style scoped>
/* 画布壳参与工作台 flex 高度布局：高度由工作台外层决定，不使用固定 vh 扣减 */
.kg-canvas-shell {
  position: relative;
  flex: 1 1 auto;
  min-height: 360px;
  min-width: 0;
  overflow: hidden;
  background:
    radial-gradient(circle at 50% 45%, #ffffff, #f3f8ff 72%, #eaf2ff),
    repeating-linear-gradient(0deg, rgba(8, 104, 245, 0.035) 0 1px, transparent 1px 32px),
    repeating-linear-gradient(90deg, rgba(8, 104, 245, 0.035) 0 1px, transparent 1px 32px);
}

.kg-canvas-shell--fullscreen {
  min-height: 0;
}

.kg-g6-container {
  width: 100%;
  height: 100%;
}

/* 小地图固定于真实画布右下角（16px），全屏模式下同样成立 */
.kg-minimap-holder {
  position: absolute;
  right: 16px;
  bottom: 16px;
  z-index: 14;
  width: 156px;
  height: 100px;
  overflow: hidden;
  border: 1px solid rgba(180, 205, 240, 0.9);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.92);
  box-shadow: 0 8px 18px rgba(16, 29, 59, 0.1);
  pointer-events: auto;
}

.kg-canvas-shell--fullscreen .kg-minimap-holder {
  width: 180px;
  height: 116px;
}

/* G6 画布引擎会向其容器注入 position: relative（内联），
   内层容器只需铺满 holder，定位完全由外层承担。 */
.kg-minimap-inner {
  width: 100%;
  height: 100%;
}

.kg-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  background: rgba(248, 251, 255, 0.88);
}

.kg-hover-name {
  position: absolute;
  top: 14px;
  left: 50%;
  z-index: 16;
  max-width: min(520px, 72%);
  padding: 6px 12px;
  border: 1px solid #bfd7fb;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.96);
  color: var(--admin-ink);
  font-size: 12px;
  font-weight: 600;
  box-shadow: 0 6px 16px rgba(16, 29, 59, 0.1);
  transform: translateX(-50%);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  pointer-events: none;
}

.kg-loading-pill {
  position: absolute;
  top: 14px;
  right: 14px;
  z-index: 15;
  padding: 6px 12px;
  border: 1px solid #bfd7fb;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.95);
  color: #0868f5;
  font-size: 12px;
  font-weight: 600;
  box-shadow: 0 6px 16px rgba(16, 29, 59, 0.08);
}

.kg-zoom-dock {
  position: absolute;
  left: 14px;
  bottom: 14px;
  z-index: 15;
  display: flex;
  flex-direction: column;
  align-items: center;
  overflow: hidden;
  border: 1px solid var(--admin-border);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 8px 18px rgba(16, 29, 59, 0.1);
}

.kg-zoom-dock button {
  display: flex;
  width: 36px;
  height: 36px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-bottom: 1px solid #eef3fc;
  background: transparent;
  color: var(--admin-ink);
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}

.kg-zoom-dock button:last-child {
  border-bottom: 0;
}

.kg-zoom-dock button:hover {
  background: #eef5ff;
  color: #0868f5;
}

.kg-zoom-dock button:focus-visible {
  outline: 2px solid #3188ff;
  outline-offset: -2px;
}

.kg-zoom-value {
  padding: 4px 6px;
  border-bottom: 1px solid #eef3fc;
  color: var(--admin-muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  user-select: none;
}

.kg-ctx-menu {
  position: absolute;
  z-index: 40;
  display: flex;
  flex-direction: column;
  min-width: 156px;
  padding: 6px;
  border: 1px solid #c9ddf8;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 12px 28px rgba(16, 29, 59, 0.16);
}

.kg-ctx-menu button {
  padding: 7px 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-ink);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}

.kg-ctx-menu button:hover {
  background: #eef5ff;
  color: #0868f5;
}

@media (prefers-reduced-motion: reduce) {
  .kg-zoom-dock button {
    transition: none;
  }
}
</style>
