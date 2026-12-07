<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  intelligence: { type: Object, default: null },
  days: { type: Number, default: 90 },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['update:days', 'refresh', 'exploreDomain'])
const domainFilter = ref('')

const filteredDomains = computed(() => {
  const list = props.intelligence?.domains || []
  const kw = domainFilter.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter((item) => String(item.domain || '').toLowerCase().includes(kw))
})

const maxVolume = computed(() => {
  let m = 1
  for (const row of filteredDomains.value) {
    m = Math.max(m, Number(row.achievementCount || 0), Number(row.demandCount || 0))
  }
  return m
})
</script>

<template>
  <section class="panel kg-intel-card">
    <div class="kg-intel-head">
      <div>
        <h3>产业供需缺口分析</h3>
        <p v-if="intelligence?.disclaimer" class="kg-disclaimer">
          口径：{{ intelligence.disclaimer.coverageScope }}（{{ intelligence.disclaimer.period }}）—
          {{ intelligence.disclaimer.definition }}（{{ intelligence.disclaimer.freshnessNote }}）
        </p>
      </div>
      <div class="kg-intel-controls">
        <select :value="days" class="kg-select" @change="emit('update:days', Number($event.target.value))">
          <option :value="90">近 90 天</option>
          <option :value="180">近 180 天</option>
          <option :value="365">近 365 天</option>
          <option :value="0">全量已发布</option>
        </select>
        <input v-model="domainFilter" class="kg-input" placeholder="按领域名称过滤" />
        <button type="button" class="default-btn" :disabled="loading" @click="emit('refresh')">刷新</button>
      </div>
    </div>

    <div v-if="filteredDomains.length" class="table-wrapper">
      <table class="data-table">
        <thead>
          <tr>
            <th>技术领域</th>
            <th>成果数</th>
            <th>需求数</th>
            <th>供需对比分布</th>
            <th>缺口指数</th>
            <th>探索</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in filteredDomains" :key="row.domain">
            <td><strong>{{ row.domain }}</strong></td>
            <td>{{ row.achievementCount }}</td>
            <td>{{ row.demandCount }}</td>
            <td class="kg-bar-cell">
              <div class="kg-bars">
                <span
                  class="kg-bar ach"
                  :style="{ width: `${Math.max(4, Math.round((row.achievementCount / maxVolume) * 100))}%` }"
                  :title="`成果 ${row.achievementCount}`"
                ></span>
                <span
                  class="kg-bar dem"
                  :style="{ width: `${Math.max(4, Math.round((row.demandCount / maxVolume) * 100))}%` }"
                  :title="`需求 ${row.demandCount}`"
                ></span>
              </div>
            </td>
            <td>
              <span :class="['kg-gap', row.gapIndex > 0 ? 'pos' : 'neg']">
                {{ row.gapIndex > 0 ? `+${row.gapIndex}` : row.gapIndex }}
              </span>
            </td>
            <td>
              <button type="button" class="default-btn kg-mini-btn" @click="emit('exploreDomain', row.domain)">
                进入图谱
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="kg-empty-tip">当前统计周期内暂无领域供需记录。</p>
  </section>
</template>

<style scoped>
.kg-intel-card {
  padding: 18px 20px;
}

.kg-intel-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}

.kg-intel-head h3 {
  margin: 0;
  color: var(--admin-ink);
  font-size: 16px;
}

.kg-disclaimer {
  margin: 4px 0 0;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.5;
}

.kg-intel-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.kg-select,
.kg-input {
  height: 34px;
  padding: 0 10px;
  border: 1px solid #cbdcf6;
  border-radius: 9px;
  background: #fff;
  font-size: 13px;
}

.kg-intel-controls button {
  height: 34px;
  padding: 0 14px;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.data-table th,
.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--admin-border);
  text-align: left;
}

.kg-bar-cell {
  min-width: 180px;
}

.kg-bars {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.kg-bar {
  display: block;
  height: 6px;
  border-radius: 999px;
}

.kg-bar.ach {
  background: #2bc39f;
}

.kg-bar.dem {
  background: #f7a42f;
}

.kg-gap {
  font-weight: 700;
}

.kg-gap.pos {
  color: #d97706;
}

.kg-gap.neg {
  color: #059669;
}

.kg-mini-btn {
  padding: 4px 10px;
  font-size: 12px;
}

.kg-empty-tip {
  color: var(--admin-muted);
  font-size: 13px;
}
</style>
