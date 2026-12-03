<script setup>
import { canAdmin } from "../../../utils/adminAccess"
import { onMounted, ref } from 'vue'
import { api } from '../../../api/client'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog } from '../../../utils/appDialog.js'

const { run: runApi } = useAbortable()

const strategies = ref([])
const query = ref('')
const scene = ref('achievement')
const strategyAId = ref('')
const strategyBId = ref('')
const running = ref(false)
const mode = ref('single')
const singleResult = ref(null)
const compareResult = ref(null)

const loadStrategies = async () => {
  const data = await runApi('/admin/ai/strategies')
  if (data !== null) {
    strategies.value = data.list || []
    if (strategies.value.length) {
      strategyAId.value = strategies.value[0].id
      strategyBId.value = strategies.value[1]?.id || strategies.value[0].id
    }
  }
}

const runSingle = async () => {
  if (!canAdmin('ai.lab.execute')) return
  if (!query.value.trim()) {
    await alertDialog('请输入测试需求')
    return
  }
  running.value = true
  mode.value = 'single'
  compareResult.value = null
  try {
    singleResult.value = await api('/admin/ai/lab/runs', {
      method: 'POST',
      body: { query: query.value, scene: scene.value, strategyId: strategyAId.value || null }
    })
  } catch (err) {
    await alertDialog(err.message || '测试执行失败')
  } finally {
    running.value = false
  }
}

const runCompare = async () => {
  if (!canAdmin('ai.lab.execute')) return
  if (!query.value.trim() || !strategyAId.value || !strategyBId.value) {
    await alertDialog('请输入测试需求并选择对比策略 A/B')
    return
  }
  running.value = true
  mode.value = 'compare'
  singleResult.value = null
  try {
    compareResult.value = await api('/admin/ai/lab/comparisons', {
      method: 'POST',
      body: {
        query: query.value,
        scene: scene.value,
        strategyAId: strategyAId.value,
        strategyBId: strategyBId.value
      }
    })
  } catch (err) {
    await alertDialog(err.message || '策略对比执行失败')
  } finally {
    running.value = false
  }
}

onMounted(loadStrategies)
</script>

<template>
  <div class="lab-grid">
    <section class="lab-panel">
      <h3>测试输入与策略选择</h3>
      <label>测试需求 *</label>
      <textarea v-model="query" rows="4" placeholder="如：寻找新能源电池热管理或储能电极材料相关科技成果"></textarea>
      <label>推荐场景</label>
      <select v-model="scene">
        <option value="achievement">科技成果推荐</option>
        <option value="demand">技术需求推荐</option>
      </select>
      <label>策略 A（单测 / 基准）</label>
      <select v-model="strategyAId">
        <option v-for="s in strategies" :key="s.id" :value="s.id">{{ s.versionNo }} - {{ s.name }}</option>
      </select>
      <label>策略 B（A/B 对比候选）</label>
      <select v-model="strategyBId">
        <option v-for="s in strategies" :key="s.id" :value="s.id">{{ s.versionNo }} - {{ s.name }}</option>
      </select>
      <div class="btn-row">
        <button type="button" class="primary-btn" :disabled="running || !canAdmin('ai.lab.execute')" title="需要 ai.lab.execute 权限" @click="runSingle">
          {{ running ? '执行中…' : '开始单次测试' }}
        </button>
        <button type="button" class="default-btn" :disabled="running || !canAdmin('ai.lab.execute')" title="需要 ai.lab.execute 权限" @click="runCompare">A/B 策略对比</button>
      </div>
      <p class="iso-note">实验请求直接检索已发布公开资源，完全隔离于真实用户会话与线上运营统计。</p>
    </section>

    <section class="lab-panel">
      <h3>{{ mode === 'compare' ? 'A/B 策略对比结果' : '实际推荐结果' }}</h3>
      <template v-if="mode === 'single' && singleResult">
        <div class="res-item" v-for="item in singleResult.items" :key="item.id">
          <div class="r-head">
            <strong>#{{ item.rank }} {{ item.title }}</strong>
            <span class="score">得分 {{ item.score }}</span>
          </div>
          <div class="r-meta">机构：{{ item.orgName }} · 资源ID：{{ item.id }}</div>
        </div>
        <p v-if="!singleResult.items?.length" class="empty">未检索到匹配已发布资源</p>
      </template>

      <template v-else-if="mode === 'compare' && compareResult">
        <div class="ab-cols">
          <div>
            <h4>策略 A ({{ compareResult.strategyA?.versionNo }})</h4>
            <div class="res-item" v-for="item in compareResult.a?.items" :key="'a'+item.id">
              <strong>#{{ item.rank }} {{ item.title }}</strong>
              <div class="r-meta">得分 {{ item.score }}</div>
            </div>
          </div>
          <div>
            <h4>策略 B ({{ compareResult.strategyB?.versionNo }})</h4>
            <div class="res-item" v-for="item in compareResult.b?.items" :key="'b'+item.id">
              <strong>#{{ item.rank }} {{ item.title }}</strong>
              <div class="r-meta">得分 {{ item.score }}</div>
            </div>
          </div>
        </div>
      </template>

      <p v-else class="empty">在左侧输入测试需求并点击「开始单次测试」</p>
    </section>

    <section class="lab-panel">
      <h3>算法执行分析</h3>
      <template v-if="singleResult">
        <div class="kv"><span>策略版本</span><strong>{{ singleResult.strategy?.versionNo }}</strong></div>
        <div class="kv"><span>召回候选数</span><strong>{{ singleResult.candidateCount }}</strong></div>
        <div class="kv"><span>最终返回数</span><strong>{{ singleResult.items?.length || 0 }}</strong></div>
        <div class="kv"><span>检索耗时</span><strong>{{ singleResult.latencyMs }} ms</strong></div>
        <div class="kv"><span>原始词</span><strong>{{ singleResult.expansion?.original?.join('、') || '-' }}</strong></div>
        <div class="kv"><span>词库扩展</span><strong>{{ singleResult.expansion?.expanded?.map(e => e.term).join('、') || '无' }}</strong></div>
      </template>
      <template v-else-if="compareResult">
        <div class="kv"><span>共同召回结果</span><strong>{{ compareResult.summary?.commonCount }} 条</strong></div>
        <div class="kv"><span>仅策略 A 召回</span><strong>{{ compareResult.summary?.onlyACount }} 条</strong></div>
        <div class="kv"><span>仅策略 B 召回</span><strong>{{ compareResult.summary?.onlyBCount }} 条</strong></div>
        <div class="kv"><span>策略 A 耗时</span><strong>{{ compareResult.a?.latencyMs }} ms</strong></div>
        <div class="kv"><span>策略 B 耗时</span><strong>{{ compareResult.b?.latencyMs }} ms</strong></div>
      </template>
      <p v-else class="empty">运行测试后展示词库扩展、候选召回与耗时指标</p>
    </section>
  </div>
</template>

<style scoped>
.lab-grid { display: grid; grid-template-columns: 320px 1fr 300px; gap: 16px; }
.lab-panel { padding: 16px 18px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.lab-panel h3 { margin: 0 0 12px; padding-left: 8px; border-left: 3px solid #1677ff; font-size: 15px; color: #0f172a; }
.lab-panel label { display: block; margin: 10px 0 6px; font-size: 13px; font-weight: 600; color: #334155; }
.lab-panel textarea, .lab-panel select { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }
.btn-row { display: flex; gap: 8px; margin-top: 14px; }
.primary-btn { flex: 1; padding: 8px 12px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.default-btn { padding: 8px 12px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; color: #475569; font-size: 13px; }
.iso-note { margin: 12px 0 0; color: #64748b; font-size: 12px; line-height: 1.5; }

.res-item { padding: 10px 12px; margin-bottom: 8px; border: 1px solid #e8eef5; border-radius: 8px; background: #f8fafc; }
.r-head { display: flex; justify-content: space-between; gap: 8px; font-size: 13.5px; color: #0f172a; }
.score { padding: 2px 8px; border-radius: 999px; background: #eff6ff; color: #1d4ed8; font-size: 12px; font-weight: 600; white-space: nowrap; }
.r-meta { margin-top: 4px; color: #64748b; font-size: 12px; }
.ab-cols { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.ab-cols h4 { margin: 0 0 8px; font-size: 13.5px; }

.kv { display: flex; justify-content: space-between; padding: 8px 0; border-bottom: 1px solid #f1f5f9; font-size: 13px; }
.kv span { color: #64748b; }
.kv strong { color: #0f172a; text-align: right; max-width: 60%; }
.empty { text-align: center; color: #94a3b8; padding: 36px 12px; font-size: 13px; }

@media (max-width: 1200px) {
  .lab-grid { grid-template-columns: 1fr; }
}
</style>
