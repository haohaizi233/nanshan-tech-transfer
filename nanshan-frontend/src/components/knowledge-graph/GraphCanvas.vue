<script setup>
import { ref, watch } from 'vue'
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
const contextMenu = ref({ visible: false, x: 0, y: 0, nodeId: null })

const renderer = useGraphRenderer(canvasEl, {
  onNodeClick: (id) => {
    contextMenu.value.visible = false
    emit('nodeClick', id)
  },
  onNodeDblClick: (id) => {
    contextMenu.value.visible = false
    emit('nodeDblClick', id)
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
})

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

function triggerMenu(action) {
  const nid = contextMenu.value.nodeId
  contextMenu.value.visible = false
  if (nid) emit('contextAction', { action, nodeId: nid })
}

defineExpose({
  fitView: () => renderer.fitView(),
  focusNode: (id) => renderer.focusNode(id),
  switchLayout: (lt) => renderer.switchLayout(lt, props.focusNodeId),
})
</script>

<template>
  <div class="kg-canvas-shell">
    <div ref="canvasEl" class="kg-g6-container"></div>

    <div v-if="!graphData?.nodes?.length" class="kg-overlay">
      <GraphEmptyState
        :has-error="hasError"
        :error-msg="errorMsg"
        @search-default="emit('searchDefault')"
        @build-graph="emit('buildGraph')"
      />
    </div>

    <div v-if="loading" class="kg-loading-pill">图谱计算中...</div>

    <!-- 左下角缩放与布局控件（对齐原型） -->
    <div v-if="graphData?.nodes?.length" class="kg-zoom-dock" aria-label="画布控制">
      <button type="button" title="放大" @click="renderer.zoomIn()">+</button>
      <button type="button" title="缩小" @click="renderer.zoomOut()">−</button>
      <button type="button" title="适应画布" @click="renderer.fitView()">⛶</button>
      <button
        type="button"
        title="切换布局"
        @click="emit('switchLayout', layoutType === 'force' ? 'radial' : layoutType === 'radial' ? 'dagre' : 'force')"
      >
        ◈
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
.kg-canvas-shell {
  position: relative;
  width: 100%;
  height: clamp(500px, calc(100vh - 330px), 760px);
  background: radial-gradient(circle at 50% 45%, #ffffff, #f3f8ff 72%, #eaf2ff);
  overflow: hidden;
}

.kg-g6-container {
  width: 100%;
  height: 100%;
}

.kg-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  background: rgba(248, 251, 255, 0.88);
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
  overflow: hidden;
  border: 1px solid var(--admin-border);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 8px 18px rgba(16, 29, 59, 0.1);
}

.kg-zoom-dock button {
  width: 34px;
  height: 34px;
  border: 0;
  border-bottom: 1px solid #eef3fc;
  background: transparent;
  color: var(--admin-ink);
  font-size: 15px;
  cursor: pointer;
}

.kg-zoom-dock button:last-child {
  border-bottom: 0;
}

.kg-zoom-dock button:hover {
  background: #eef5ff;
  color: #0868f5;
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
</style>
