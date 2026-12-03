<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../../../api/client'
import { requestAdminStepUp } from '../../../utils/adminStepUp'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog, confirmDialog } from '../../../utils/appDialog.js'
import { adminPermissionContext } from '../../../utils/adminAccess'
import { hasAdminPerm } from '../../../utils/adminPermissions'

const { runBatch } = useAbortable()
const subTab = ref('strategies')

// ── 策略版本 ──
const schema = ref([])
const strategies = ref([])
const selectedId = ref(null)
const formName = ref('')
const formReason = ref('')
const formParams = reactive({})
const saving = ref(false)
const canEdit = computed(() => hasAdminPerm(adminPermissionContext.value, 'ai.strategy.edit'))
const canPublish = computed(() => hasAdminPerm(adminPermissionContext.value, 'ai.strategy.publish'))
const canRollback = computed(() => hasAdminPerm(adminPermissionContext.value, 'ai.strategy.rollback'))

// ── 行业词库 ──
const taxKeyword = ref('')
const taxonomy = ref([])
const taxModal = ref(false)
const taxEditId = ref(null)
const taxForm = reactive({
  standardTerm: '',
  category: '通用技术',
  relationType: 'synonym',
  synonyms: '',
  relatedTerms: '',
  enAbbr: '',
  enName: '',
  enabled: true
})
const testQuery = ref('')
const testResult = ref(null)
const taxVersions = ref([])
const taxDiff = ref(null)

async function loadTaxRelease() {
  const [versions, diff] = await Promise.all([
    api('/admin/ai/taxonomy/versions'),
    api('/admin/ai/taxonomy/diff')
  ])
  taxVersions.value = versions.list || []
  taxDiff.value = diff
}

async function openTaxonomy() {
  subTab.value = 'taxonomy'
  try {
    await loadTaxRelease()
  } catch (err) {
    taxDiff.value = null
    await alertDialog(err.message || '无法加载词库版本')
  }
}

async function releaseTaxonomy(version = null) {
  if (saving.value || (version ? !canRollback.value : !canEdit.value || !taxDiff.value?.hasChanges)) return
  const requestPayload = version ? {} : {
    expectedActiveVersion: taxDiff.value.publishedVersion || '',
    contentHash: taxDiff.value.draftContentHash,
  }
  saving.value = true
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: version ? 'admin_ai_taxonomy_rollback' : 'admin_ai_taxonomy_publish',
      targetResource: version ? String(version.id) : 'taxonomy',
      title: version ? '回滚行业词库二次认证' : '发布行业词库二次认证',
      description: version ? `确认恢复词库 ${version.versionNo}？` : `确认发布 ${taxDiff.value.draftCount} 条已保存术语？`,
      requestPayload,
    })
    await api(version ? `/admin/ai/taxonomy/versions/${version.id}/rollback` : '/admin/ai/taxonomy/publish', {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: requestPayload,
    })
    await loadTaxRelease()
    await alertDialog(version ? '词库已回滚' : '词库已发布')
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '词库操作失败')
  } finally {
    saving.value = false
  }
}

const selectedStrategy = computed(() => strategies.value.find((s) => s.id === selectedId.value) || null)
const publishedStrategy = computed(() => strategies.value.find((s) => s.status === 'published') || null)
const canEditSelected = computed(() => selectedStrategy.value && ['draft', 'testing'].includes(selectedStrategy.value.status))

const selectStrategy = (s) => {
  selectedId.value = s.id
  formName.value = s.name
  formReason.value = s.changeReason || ''
  for (const spec of schema.value) {
    formParams[spec.key] = s.params?.[spec.key] ?? spec.default
  }
}

const loadAll = async () => {
  await runBatch(async (req) => {
    const [st, tx] = await Promise.all([
      req('/admin/ai/strategies'),
      req('/admin/ai/taxonomy', { params: { keyword: taxKeyword.value.trim() } })
    ])
    if (st === null || tx === null) return
    schema.value = st.schema || []
    strategies.value = st.list || []
    if (strategies.value.length && !selectedId.value) {
      selectStrategy(strategies.value[0])
    } else if (selectedId.value) {
      const found = strategies.value.find((x) => x.id === selectedId.value)
      if (found) selectStrategy(found)
    }
    taxonomy.value = tx.list || []
  })
}

const createDraft = async () => {
  if (!canEdit.value || saving.value) return
  saving.value = true
  try {
    const res = await api('/admin/ai/strategies', {
      method: 'POST',
      body: {
        name: `${formName.value || '新推荐策略'} (草稿)`,
        changeReason: '基于当前参数创建策略草稿',
        params: { ...formParams }
      }
    })
    selectedId.value = res.id
    await loadAll()
    await alertDialog('策略草稿已创建（未发布前不影响线上推荐）')
  } catch (err) {
    await alertDialog(err.message || '创建草稿失败')
  } finally {
    saving.value = false
  }
}

const saveDraft = async () => {
  if (!canEdit.value || !canEditSelected.value || saving.value) return
  saving.value = true
  try {
    await api(`/admin/ai/strategies/${selectedStrategy.value.id}`, {
      method: 'PATCH',
      body: { name: formName.value, changeReason: formReason.value, params: { ...formParams } }
    })
    await loadAll()
    await alertDialog('草稿参数已保存')
  } catch (err) {
    await alertDialog(err.message || '保存失败')
  } finally {
    saving.value = false
  }
}

const publishSelected = async () => {
  if (!canPublish.value || saving.value || !canEditSelected.value) return
  const draft = selectedStrategy.value
  if (!draft.paramsHash) {
    await alertDialog('草稿参数校验未通过，请保存或刷新草稿后重试')
    return
  }
  const requestPayload = {
    expectedActiveVersion: publishedStrategy.value?.versionNo || '',
    paramsHash: draft.paramsHash
  }
  const reason = formReason.value || '策略审核发布'
  saving.value = true
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: 'admin_ai_strategy_publish',
      targetResource: String(draft.strategyId),
      title: '发布 AI 推荐策略二次认证',
      description: `确认发布已保存的策略 ${draft.versionNo}？发布后将立即影响线上 AI 推荐。`,
      requestPayload
    })
    await api(`/admin/ai/strategies/${draft.strategyId}/publish`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: { ...requestPayload, reason }
    })
    await loadAll()
    await alertDialog('策略已发布生效')
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '发布失败')
  } finally {
    saving.value = false
  }
}

const rollbackTo = async (s) => {
  if (!canRollback.value) return
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: 'admin_ai_strategy_rollback',
      targetResource: String(s.id),
      title: '回滚 AI 推荐策略二次认证',
      description: `确认将线上策略回滚至 ${s.versionNo}？`
    })
    await api(`/admin/ai/strategies/${s.id}/rollback`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: { reason: '后台版本回滚' }
    })
    await loadAll()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '回滚失败')
  }
}

const openTaxCreate = () => {
  taxEditId.value = null
  Object.assign(taxForm, { standardTerm: '', category: '通用技术', relationType: 'synonym', synonyms: '', relatedTerms: '', enAbbr: '', enName: '', enabled: true })
  taxModal.value = true
}

const openTaxEdit = (t) => {
  taxEditId.value = t.id
  Object.assign(taxForm, {
    standardTerm: t.standardTerm,
    category: t.category,
    relationType: t.relationType,
    synonyms: (t.synonyms || []).join(', '),
    relatedTerms: (t.relatedTerms || []).join(', '),
    enAbbr: t.enAbbr || '',
    enName: t.enName || '',
    enabled: t.enabled
  })
  taxModal.value = true
}

const saveTax = async () => {
  if (!canEdit.value) return
  try {
    if (taxEditId.value) {
      await api(`/admin/ai/taxonomy/${taxEditId.value}`, { method: 'PATCH', body: { ...taxForm } })
    } else {
      await api('/admin/ai/taxonomy', { method: 'POST', body: { ...taxForm } })
    }
    taxModal.value = false
    await loadAll()
    await loadTaxRelease()
  } catch (err) {
    await alertDialog(err.message || '保存失败')
  }
}

const removeTax = async (t) => {
  if (!canEdit.value) return
  const ok = await confirmDialog(`确认删除术语「${t.standardTerm}」？`)
  if (!ok) return
  await api(`/admin/ai/taxonomy/${t.id}`, { method: 'DELETE' })
  await loadAll()
  await loadTaxRelease()
}

const runTaxTest = async () => {
  if (!testQuery.value.trim()) return
  testResult.value = await api('/admin/ai/taxonomy/test', {
    method: 'POST',
    body: { query: testQuery.value, maxExpanded: formParams.maxExpandedTerms || 4 }
  })
}

onMounted(loadAll)
</script>

<template>
  <div class="strategy-page">
    <div class="sub-tabs">
      <button type="button" :class="{ active: subTab === 'strategies' }" @click="subTab = 'strategies'">推荐策略版本</button>
      <button type="button" :class="{ active: subTab === 'taxonomy' }" @click="openTaxonomy">行业术语词库</button>
    </div>

    <div v-if="subTab === 'strategies'" class="strat-layout">
      <aside class="ver-list">
        <div class="side-head">
          <h3>策略版本列表</h3>
          <button type="button" class="mini-btn" :disabled="saving || !canEdit" title="需要策略编辑权限" @click="createDraft">+ 复制为草稿</button>
        </div>
        <button
          v-for="s in strategies"
          :key="s.id"
          type="button"
          class="ver-item"
          :class="{ active: s.id === selectedId }"
          @click="selectStrategy(s)"
        >
          <div class="v-top">
            <strong>{{ s.versionNo }}</strong>
            <span class="pill" :class="s.status">{{ s.status === 'published' ? '生效中' : s.status === 'draft' ? '草稿' : '历史' }}</span>
          </div>
          <div class="v-name">{{ s.name }}</div>
        </button>
      </aside>

      <section class="param-panel" v-if="selectedStrategy">
        <div class="panel-head">
          <div>
            <h2>{{ selectedStrategy.name }} ({{ selectedStrategy.versionNo }})</h2>
            <p class="note">仅草稿可编辑；保存草稿后可去「推荐实验室」执行 A/B 对比，再审核发布。</p>
          </div>
          <div class="head-actions">
            <button v-if="canEditSelected" type="button" class="default-btn" :disabled="saving || !canEdit" title="需要策略编辑权限" @click="saveDraft">保存草稿</button>
            <button v-if="canEditSelected" type="button" class="primary-btn" :disabled="saving || !canPublish" title="需要策略发布权限" @click="publishSelected">发布生效</button>
            <button v-if="selectedStrategy.status === 'retired'" type="button" class="default-btn" :disabled="!canRollback" title="需要策略回滚权限" @click="rollbackTo(selectedStrategy)">回滚至此版本</button>
          </div>
        </div>

        <div class="meta-row">
          <input v-model="formName" :disabled="!canEditSelected" placeholder="策略名称" />
          <input v-model="formReason" :disabled="!canEditSelected" placeholder="变更说明" />
        </div>

        <div class="params-grid">
          <div v-for="spec in schema" :key="spec.key" class="param-card">
            <div class="p-head">
              <strong>{{ spec.label }}</strong>
              <small>{{ spec.key }}</small>
            </div>
            <p class="p-desc">{{ spec.desc }}</p>
            <div v-if="spec.type === 'int'" class="slider-row">
              <input v-model.number="formParams[spec.key]" type="range" :min="spec.min" :max="spec.max" :disabled="!canEditSelected" />
              <input v-model.number="formParams[spec.key]" type="number" class="num-input" :min="spec.min" :max="spec.max" :disabled="!canEditSelected" />
            </div>
            <label v-else-if="spec.type === 'bool'" class="bool-row">
              <input v-model="formParams[spec.key]" type="checkbox" :disabled="!canEditSelected" />
              <span>{{ formParams[spec.key] ? '已启用' : '已关闭（走确定性规则降级）' }}</span>
            </label>
            <select v-else v-model="formParams[spec.key]" :disabled="!canEditSelected">
              <option v-for="opt in spec.options" :key="opt" :value="opt">{{ opt }}</option>
            </select>
          </div>
        </div>
      </section>
    </div>

    <div v-else class="tax-wrap">
      <section v-if="taxDiff" class="test-card">
        <h3>词库发布</h3>
        <p>线上版本 {{ taxDiff.publishedVersion || '尚未发布' }}，草稿 {{ taxDiff.draftCount }} 条</p>
        <p v-if="taxDiff.added.length">新增 {{ taxDiff.added.join('、') }}</p>
        <p v-if="taxDiff.modified.length">修改 {{ taxDiff.modified.join('、') }}</p>
        <p v-if="taxDiff.removed.length">移除 {{ taxDiff.removed.join('、') }}</p>
        <button type="button" class="primary-btn" :disabled="saving || !canEdit || !taxDiff.hasChanges" title="需要词库编辑权限和待发布变更" @click="releaseTaxonomy()">发布词库</button>
        <ul v-if="taxVersions.length">
          <li v-for="version in taxVersions" :key="version.id">
            {{ version.versionNo }}（{{ version.termCount }} 条）
            <button v-if="version.status === 'retired'" type="button" class="link-btn" :disabled="saving || !canRollback" @click="releaseTaxonomy(version)">回滚</button>
          </li>
        </ul>
      </section>
      <section class="test-card">
        <div class="test-row">
          <input v-model="testQuery" placeholder="输入测试术语或自然语言需求（如：机器视觉缺陷检测）" @keyup.enter="runTaxTest" />
          <button type="button" class="primary-btn" @click="runTaxTest">测试扩展效果</button>
          <button type="button" class="default-btn" :disabled="!canEdit" title="需要词库编辑权限" @click="openTaxCreate">+ 新增术语</button>
        </div>
        <div v-if="testResult" class="test-out">
          <span>原始词：{{ testResult.original?.join('、') || '-' }}</span>
          <span>扩展词：{{ testResult.expanded?.map(e => `${e.term}(${e.type})`).join('、') || '无命中扩展' }}</span>
        </div>
      </section>

      <section class="table-card">
        <SmartTable>
          <table>
            <thead>
              <tr>
                <th>标准术语</th>
                <th>行业分类</th>
                <th>关系类型</th>
                <th>同义词</th>
                <th>关联词</th>
                <th>英文缩写</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!taxonomy.length"><td colspan="8" class="empty">暂无行业术语，点击「+ 新增术语」添加</td></tr>
              <tr v-for="t in taxonomy" :key="t.id">
                <td><strong>{{ t.standardTerm }}</strong></td>
                <td>{{ t.category }}</td>
                <td>{{ t.relationType }}</td>
                <td>{{ (t.synonyms || []).join('、') || '-' }}</td>
                <td>{{ (t.relatedTerms || []).join('、') || '-' }}</td>
                <td>{{ t.enAbbr || '-' }}</td>
                <td>{{ t.enabled ? '启用' : '停用' }}</td>
                <td>
                  <button type="button" class="link-btn" :disabled="!canEdit" @click="openTaxEdit(t)">编辑</button>
                  <button type="button" class="link-btn warn" :disabled="!canEdit" @click="removeTax(t)">删除</button>
                </td>
              </tr>
            </tbody>
          </table>
        </SmartTable>
      </section>
    </div>

    <BaseModal
      :visible="taxModal"
      :title="taxEditId ? '编辑术语' : '新增术语'"
      size="md"
      body-class="tax-form-body"
      @close="taxModal = false"
    >
      <label>标准术语 *</label><input v-model="taxForm.standardTerm" />
      <label>行业分类</label><input v-model="taxForm.category" />
      <label>关系类型</label>
      <select v-model="taxForm.relationType">
        <option value="synonym">同义词 (synonym)</option>
        <option value="related">关联词 (related)</option>
        <option value="hypernym">上位概念 (hypernym)</option>
        <option value="hyponym">下位概念 (hyponym)</option>
        <option value="abbr">英文缩写 (abbr)</option>
      </select>
      <label>同义词（逗号分隔）</label><input v-model="taxForm.synonyms" />
      <label>关联词（逗号分隔）</label><input v-model="taxForm.relatedTerms" />
      <label>英文缩写</label><input v-model="taxForm.enAbbr" />
      <template #footer>
        <button type="button" class="default-btn" @click="taxModal = false">取消</button>
        <button type="button" class="primary-btn" @click="saveTax">保存</button>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.sub-tabs { display: flex; gap: 8px; margin-bottom: 14px; }
.sub-tabs button { padding: 7px 14px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; font-size: 13px; color: #475569; }
.sub-tabs button.active { border-color: #1677ff; background: #eff6ff; color: #1677ff; font-weight: 600; }

.strat-layout { display: grid; grid-template-columns: 280px 1fr; gap: 16px; }
.ver-list, .param-panel { padding: 16px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.side-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.side-head h3 { margin: 0; font-size: 15px; }
.mini-btn { padding: 4px 10px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; color: #1677ff; font-size: 12px; }
.ver-item { display: block; width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 8px; border: 1px solid #edf1f5; border-radius: 8px; background: #f8fafc; }
.ver-item.active { border-color: #1677ff; background: #eff6ff; }
.v-top { display: flex; justify-content: space-between; font-size: 13px; }
.v-name { margin-top: 4px; color: #475569; font-size: 12.5px; }
.pill { padding: 2px 8px; border-radius: 999px; font-size: 11px; background: #f1f5f9; color: #64748b; }
.pill.published { background: #ecfdf5; color: #059669; }
.pill.draft { background: #fffbeb; color: #b45309; }

.panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.panel-head h2 { margin: 0 0 4px; font-size: 16px; }
.note { margin: 0; color: #64748b; font-size: 12.5px; }
.head-actions { display: flex; gap: 8px; }
.primary-btn { padding: 7px 14px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.default-btn { padding: 7px 14px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; color: #475569; font-size: 13px; }

.meta-row { display: grid; grid-template-columns: 240px 1fr; gap: 10px; margin-bottom: 14px; }
.meta-row input { padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }
.params-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.param-card { padding: 12px 14px; border: 1px solid #e8eef5; border-radius: 8px; background: #f8fafc; }
.p-head { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }
.p-head small { color: #94a3b8; }
.p-desc { margin: 0 0 10px; color: #64748b; font-size: 12px; }
.slider-row { display: flex; align-items: center; gap: 10px; }
.slider-row input[type="range"] { flex: 1; }
.num-input { width: 64px; padding: 4px 6px; border: 1px solid #dbe2ec; border-radius: 6px; text-align: center; }
.bool-row { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; }

.test-card, .table-card { margin-bottom: 16px; padding: 14px 16px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.table-card { padding: 8px 0 0; }
.test-row { display: flex; gap: 10px; }
.test-row input { flex: 1; padding: 8px 12px; border: 1px solid #dbe2ec; border-radius: 7px; font-size: 13px; }
.test-out { display: flex; gap: 20px; margin-top: 10px; padding: 8px 12px; border-radius: 6px; background: #f8fafc; font-size: 12.5px; color: #334155; }
table th, table td { height: 46px; padding: 0 12px; border-bottom: 1px solid #edf1f5; font-size: 13px; text-align: left; }
table th { background: #f8fafc; font-weight: 600; }
.empty { text-align: center !important; color: #94a3b8 !important; padding: 24px 0 !important; }
.link-btn { border: 0; background: transparent; color: #1677ff; font-size: 12.5px; margin-right: 8px; }
.link-btn.warn { color: #e11d48; }
:deep(.tax-form-body label) { display: block; margin: 12px 0 6px; }
:deep(.tax-form-body label:first-child) { margin-top: 0; }
@media (max-width: 1180px) {
  .strat-layout, .params-grid { grid-template-columns: 1fr; }
}
</style>
