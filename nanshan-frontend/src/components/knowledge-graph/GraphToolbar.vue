<script setup>
import { computed, ref } from 'vue'
import { LAYOUT_OPTIONS, getEntityMeta } from '../../utils/knowledge-graph/graphConstants'

const props = defineProps({
  entityType: { type: String, required: true },
  searchKeyword: { type: String, default: '' },
  searchResults: { type: Array, default: () => [] },
  searchLoading: { type: Boolean, default: false },
  hops: { type: Number, default: 2 },
  relationFilter: { type: String, default: '' },
  relationOptions: { type: Array, default: () => [] },
  layoutType: { type: String, default: 'force' },
  loading: { type: Boolean, default: false },
  isFullscreen: { type: Boolean, default: false },
})

const emit = defineEmits([
  'update:entityType',
  'update:searchKeyword',
  'update:hops',
  'update:relationFilter',
  'search',
  'pickEntity',
  'switchLayout',
  'reset',
  'fitView',
  'toggleFullscreen',
])

const searchInputRef = ref(null)
const activeResultIndex = ref(-1)
const showNoMatch = ref(false)

const layoutOptions = LAYOUT_OPTIONS

const dropdownVisible = computed(() => props.searchResults.length > 0 || (showNoMatch.value && props.searchKeyword.trim()))

function onKeywordInput(value) {
  showNoMatch.value = false
  activeResultIndex.value = -1
  emit('update:searchKeyword', value)
}

function clearKeyword() {
  onKeywordInput('')
  emit('search')
  searchInputRef.value?.focus()
}

function commitSearch() {
  if (activeResultIndex.value >= 0 && props.searchResults[activeResultIndex.value]) {
    emit('pickEntity', props.searchResults[activeResultIndex.value])
    activeResultIndex.value = -1
    return
  }
  if (!props.searchResults.length) showNoMatch.value = true
  emit('search')
}

function onSearchKeydown(event) {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    if (!props.searchResults.length) return
    activeResultIndex.value = Math.min(activeResultIndex.value + 1, props.searchResults.length - 1)
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    if (!props.searchResults.length) return
    activeResultIndex.value = Math.max(activeResultIndex.value - 1, 0)
  } else if (event.key === 'Enter') {
    event.preventDefault()
    commitSearch()
  } else if (event.key === 'Escape') {
    activeResultIndex.value = -1
    showNoMatch.value = false
    emit('update:searchKeyword', props.searchKeyword)
  }
}

function pickResult(item) {
  activeResultIndex.value = -1
  showNoMatch.value = false
  emit('pickEntity', item)
}

function moveHop(delta) {
  const values = [1, 2, 3]
  const idx = values.indexOf(props.hops)
  const next = values[Math.min(values.length - 1, Math.max(0, idx + delta))]
  if (next !== props.hops) emit('update:hops', next)
}

function onHopKeydown(event) {
  if (event.key === 'ArrowRight' || event.key === 'ArrowUp') {
    event.preventDefault()
    moveHop(1)
  } else if (event.key === 'ArrowLeft' || event.key === 'ArrowDown') {
    event.preventDefault()
    moveHop(-1)
  }
}

const entityTypes = [
  { value: 'achievement', label: '成果' },
  { value: 'demand', label: '需求' },
  { value: 'institution', label: '机构' },
  { value: 'inventor', label: '发明人' },
  { value: 'technology', label: '技术主题' },
]

function resultMeta(item) {
  return getEntityMeta(item?.entityType)
}
</script>

<template>
  <div class="kg-toolbar">
    <!-- 搜索组 -->
    <div class="kg-toolbar-group kg-search-wrap">
      <div class="kg-search-box">
        <svg class="kg-search-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <circle cx="7" cy="7" r="4.5" stroke="currentColor" stroke-width="1.6" fill="none" />
          <path d="M10.5 10.5L14 14" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
        </svg>
        <input
          ref="searchInputRef"
          :value="searchKeyword"
          class="kg-search-input"
          placeholder="搜索实体：成果、技术主题、科研机构…"
          role="combobox"
          aria-label="搜索实体"
          :aria-expanded="dropdownVisible"
          @input="onKeywordInput($event.target.value)"
          @keydown="onSearchKeydown"
        />
        <button
          v-if="searchKeyword"
          type="button"
          class="kg-search-clear"
          title="清除搜索"
          aria-label="清除搜索"
          @click="clearKeyword"
        >
          ×
        </button>
        <span v-if="searchLoading" class="kg-search-spin" role="status" aria-label="搜索中"></span>
      </div>
      <button type="button" class="default-btn kg-btn" :disabled="loading" @click="commitSearch">搜索</button>

      <div v-if="dropdownVisible" class="kg-search-dropdown" role="listbox" aria-label="搜索结果">
        <button
          v-for="(item, index) in searchResults"
          :key="`${item.entityType}-${item.entityId}`"
          type="button"
          role="option"
          :aria-selected="index === activeResultIndex"
          :class="['kg-search-item', { active: index === activeResultIndex }]"
          @mousemove="activeResultIndex = index"
          @click="pickResult(item)"
        >
          <span class="kg-search-type" :style="{ backgroundColor: resultMeta(item).fillSoft, color: resultMeta(item).stroke }">
            {{ resultMeta(item).shortLabel }}
          </span>
          <span class="kg-search-label">{{ item.label }}</span>
        </button>
        <p v-if="!searchResults.length && showNoMatch" class="kg-search-empty">没有匹配的实体，请更换关键词</p>
      </div>
    </div>

    <!-- 筛选组 -->
    <div class="kg-toolbar-group">
      <select
        :value="entityType"
        class="kg-select"
        aria-label="实体类型"
        @change="emit('update:entityType', $event.target.value)"
      >
        <option v-for="opt in entityTypes" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
      </select>

      <div class="kg-segmented" role="radiogroup" aria-label="探索跳数" @keydown="onHopKeydown">
        <button
          v-for="h in [1, 2, 3]"
          :key="h"
          type="button"
          role="radio"
          :aria-checked="hops === h"
          :tabindex="hops === h ? 0 : -1"
          :class="['kg-segment', { active: hops === h }]"
          @click="emit('update:hops', h)"
        >
          {{ h }}跳
        </button>
      </div>

      <select
        :value="relationFilter"
        class="kg-select"
        aria-label="关系类型"
        @change="emit('update:relationFilter', $event.target.value)"
      >
        <option value="">全部关系</option>
        <option v-for="opt in relationOptions" :key="opt.value" :value="opt.value">
          {{ opt.label }}
        </option>
      </select>

      <select
        :value="layoutType"
        class="kg-select"
        aria-label="布局模式"
        @change="emit('switchLayout', $event.target.value)"
      >
        <option v-for="opt in layoutOptions" :key="opt.key" :value="opt.key">
          {{ opt.label }}（{{ opt.aux }}）
        </option>
      </select>
    </div>

    <!-- 操作组 -->
    <div class="kg-toolbar-group">
      <button type="button" class="default-btn kg-btn" :disabled="loading" @click="emit('fitView')">适应画布</button>
      <button type="button" class="default-btn kg-btn" :disabled="loading" @click="emit('reset')">重置</button>
      <button type="button" class="default-btn kg-btn kg-fullscreen-btn" @click="emit('toggleFullscreen')">
        <svg v-if="!isFullscreen" viewBox="0 0 16 16" width="15" height="15" aria-hidden="true">
          <path d="M2 6V2h4M14 6V2h-4M2 10v4h4M14 10v4h-4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none" />
        </svg>
        <svg v-else viewBox="0 0 16 16" width="15" height="15" aria-hidden="true">
          <path d="M6 2v4H2M10 2v4h4M6 14v-4H2M10 14v-4h4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none" />
        </svg>
        {{ isFullscreen ? '退出全屏' : '全屏' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.kg-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--admin-border);
  background: linear-gradient(180deg, #fafcff, #f2f7ff);
}

/* 按功能组换行，组内控件不独立换行，工具栏高度稳定 */
.kg-toolbar-group {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.kg-search-wrap {
  position: relative;
  flex: 1 1 320px;
  min-width: 260px;
}

.kg-search-box {
  position: relative;
  display: flex;
  flex: 1 1 auto;
  min-width: 0;
  align-items: center;
}

.kg-search-icon {
  position: absolute;
  left: 10px;
  color: var(--admin-muted);
  pointer-events: none;
}

.kg-search-input {
  width: 100%;
  height: 36px;
  padding: 0 30px 0 32px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
  color: var(--admin-ink);
  font-size: 13px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.kg-search-input:focus {
  border-color: #7db2ff;
  box-shadow: 0 0 0 3px rgba(49, 136, 255, 0.14);
  outline: none;
}

.kg-search-clear {
  position: absolute;
  right: 6px;
  width: 22px;
  height: 22px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
}

.kg-search-clear:hover {
  background: #eef5ff;
  color: #0868f5;
}

.kg-search-spin {
  position: absolute;
  right: 8px;
  width: 14px;
  height: 14px;
  border: 2px solid #c9dcf8;
  border-top-color: #0868f5;
  border-radius: 999px;
  animation: kg-spin 0.8s linear infinite;
}

@keyframes kg-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .kg-search-spin {
    animation-duration: 2s;
  }
  .kg-search-input,
  .kg-btn,
  .kg-segment {
    transition: none;
  }
}

.kg-search-dropdown {
  position: absolute;
  top: 42px;
  left: 0;
  right: 92px;
  z-index: 30;
  max-height: 260px;
  overflow-y: auto;
  overscroll-behavior: contain;
  border: 1px solid #c9ddf8;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 12px 24px rgba(16, 29, 59, 0.12);
}

.kg-search-item {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border: 0;
  border-bottom: 1px solid #f1f5f9;
  background: transparent;
  text-align: left;
  cursor: pointer;
  font-size: 13px;
}

.kg-search-item:hover,
.kg-search-item.active {
  background: #eef5ff;
}

.kg-search-type {
  flex: 0 0 auto;
  padding: 2px 6px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
}

.kg-search-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--admin-ink);
}

.kg-search-empty {
  margin: 0;
  padding: 12px;
  color: var(--admin-muted);
  font-size: 12px;
  text-align: center;
}

.kg-select {
  height: 36px;
  max-width: 170px;
  padding: 0 10px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
  color: var(--admin-ink);
  font-size: 13px;
}

/* 跳数 Segmented Control：统一高度、清晰选中态、支持键盘 */
.kg-segmented {
  display: inline-flex;
  padding: 2px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
}

.kg-segment {
  height: 30px;
  min-width: 44px;
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}

.kg-segment.active {
  background: var(--admin-primary);
  color: #fff;
}

.kg-segment:focus-visible {
  outline: 2px solid #3188ff;
  outline-offset: 1px;
}

.kg-btn {
  height: 36px;
  padding: 0 12px;
  font-size: 13px;
}

.kg-fullscreen-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
</style>
