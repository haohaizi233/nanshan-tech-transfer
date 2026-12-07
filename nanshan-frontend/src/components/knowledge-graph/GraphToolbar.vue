<script setup>
import { LAYOUT_OPTIONS } from '../../utils/knowledge-graph/graphConstants'

defineProps({
  entityType: { type: String, required: true },
  searchKeyword: { type: String, default: '' },
  searchResults: { type: Array, default: () => [] },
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
  'toggleFullscreen',
])
</script>

<template>
  <div class="kg-toolbar">
    <div class="kg-search-wrap">
      <input
        :value="searchKeyword"
        class="kg-search-input"
        placeholder="请输入实体名称，如：机器视觉、清华大学"
        @input="emit('update:searchKeyword', $event.target.value)"
        @keyup.enter="emit('search')"
      />
      <button type="button" class="default-btn kg-search-btn" :disabled="loading" @click="emit('search')">
        搜索
      </button>
      <div v-if="searchResults.length" class="kg-search-dropdown">
        <button
          v-for="item in searchResults"
          :key="`${item.entityType}-${item.entityId}`"
          type="button"
          class="kg-search-item"
          @click="emit('pickEntity', item)"
        >
          <span class="kg-search-type">{{ item.entityType }}#{{ item.entityId }}</span>
          <span class="kg-search-label">{{ item.label }}</span>
        </button>
      </div>
    </div>

    <select
      :value="entityType"
      class="kg-select"
      aria-label="实体类型"
      @change="emit('update:entityType', $event.target.value)"
    >
      <option value="achievement">成果</option>
      <option value="demand">需求</option>
      <option value="institution">机构</option>
      <option value="inventor">发明人</option>
      <option value="technology">技术主题</option>
    </select>

    <div class="kg-hop-group" role="group" aria-label="探索跳数">
      <button
        v-for="h in [1, 2, 3]"
        :key="h"
        type="button"
        :class="['kg-hop-btn', { active: hops === h }]"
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
      <option v-for="opt in LAYOUT_OPTIONS" :key="opt.key" :value="opt.key">
        {{ opt.label }}
      </option>
    </select>

    <button type="button" class="default-btn kg-icon-btn" :disabled="loading" @click="emit('reset')">
      重置
    </button>
    <button type="button" class="default-btn kg-icon-btn" @click="emit('toggleFullscreen')">
      {{ isFullscreen ? '退出全屏' : '全屏' }}
    </button>
  </div>
</template>

<style scoped>
.kg-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--admin-border);
  background: linear-gradient(180deg, #fafcff, #f2f7ff);
}

.kg-search-wrap {
  position: relative;
  display: flex;
  flex: 1 1 250px;
  min-width: 220px;
  gap: 6px;
}

.kg-search-input {
  flex: 1;
  min-width: 0;
  height: 34px;
  padding: 0 12px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
  color: var(--admin-ink);
  font-size: 13px;
}

.kg-search-btn {
  height: 34px;
  padding: 0 12px;
  font-size: 13px;
}

.kg-search-dropdown {
  position: absolute;
  top: 38px;
  left: 0;
  right: 0;
  z-index: 30;
  max-height: 240px;
  overflow-y: auto;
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

.kg-search-item:hover {
  background: #eef5ff;
}

.kg-search-type {
  flex: 0 0 auto;
  padding: 2px 6px;
  border-radius: 6px;
  background: #e8f1ff;
  color: #1659c7;
  font-size: 11px;
  font-weight: 600;
}

.kg-search-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--admin-ink);
}

.kg-select {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
  color: var(--admin-ink);
  font-size: 13px;
}

.kg-hop-group {
  display: inline-flex;
  padding: 2px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
}

.kg-hop-btn {
  height: 28px;
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.kg-hop-btn.active {
  background: var(--admin-primary);
  color: #fff;
}

.kg-icon-btn {
  height: 34px;
  padding: 0 12px;
  font-size: 13px;
}
</style>
