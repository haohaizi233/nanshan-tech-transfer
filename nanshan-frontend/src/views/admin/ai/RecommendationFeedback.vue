<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../../../api/client'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog } from '../../../utils/appDialog.js'

const { runBatch } = useAbortable()

const filters = reactive({ status: '', feedbackType: '' })
const rows = ref([])
const samples = ref([])
const summary = ref({ pending: 0, processing: 0, resolved: 0, rejected: 0 })
const loading = ref(false)

const modalVisible = ref(false)
const activeFb = ref(null)
const handleForm = reactive({ status: 'resolved', rootCause: 'data_quality', resolutionNote: '' })

const loadAll = async () => {
  loading.value = true
  try {
    await runBatch(async (req) => {
      const [fb, sp] = await Promise.all([
        req('/admin/ai/feedback', { params: { status: filters.status, feedbackType: filters.feedbackType } }),
        req('/admin/ai/samples')
      ])
      if (fb === null || sp === null) return
      rows.value = fb.list || []
      summary.value = fb.summary || summary.value
      samples.value = sp.list || []
    })
  } finally {
    loading.value = false
  }
}

const openHandle = (item) => {
  activeFb.value = item
  handleForm.status = item.status === 'pending' ? 'resolved' : 'resolved'
  handleForm.rootCause = item.rootCause || 'data_quality'
  handleForm.resolutionNote = item.resolutionNote || ''
  modalVisible.value = true
}

const submitHandle = async () => {
  if (!activeFb.value) return
  try {
    await api(`/admin/ai/feedback/${activeFb.value.id}/handle`, {
      method: 'POST',
      body: { ...handleForm }
    })
    modalVisible.value = false
    await loadAll()
  } catch (err) {
    await alertDialog(err.message || '处理失败')
  }
}

const convertSample = async (item) => {
  try {
    await api(`/admin/ai/feedback/${item.id}/create-sample`, {
      method: 'POST',
      body: { relevanceGrade: item.feedbackType === 'helpful' ? 3 : 0 }
    })
    await alertDialog('已脱敏并加入评测样本库')
    await loadAll()
  } catch (err) {
    await alertDialog(err.message || '转换失败')
  }
}

onMounted(loadAll)
</script>

<template>
  <div class="fb-page">
    <section class="cards-grid">
      <div class="card"><div class="k">待处理反馈</div><div class="v warn">{{ summary.pending }}</div></div>
      <div class="card"><div class="k">处理中</div><div class="v">{{ summary.processing }}</div></div>
      <div class="card"><div class="k">已解决</div><div class="v ok">{{ summary.resolved }}</div></div>
      <div class="card"><div class="k">不成立</div><div class="v">{{ summary.rejected }}</div></div>
    </section>

    <section class="filter-bar">
      <select v-model="filters.status">
        <option value="">全部处理状态</option>
        <option value="pending">待处理</option>
        <option value="processing">处理中</option>
        <option value="resolved">已解决</option>
        <option value="rejected">不成立</option>
      </select>
      <select v-model="filters.feedbackType">
        <option value="">全部反馈类型</option>
        <option value="unhelpful">无帮助 / 负向反馈</option>
        <option value="helpful">有帮助</option>
      </select>
      <button type="button" class="primary-btn" @click="loadAll">查询</button>
    </section>

    <section class="table-card">
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>反馈编号</th>
              <th>推荐摘要</th>
              <th>反馈类型</th>
              <th>反馈原因</th>
              <th>补充说明</th>
              <th>处理状态</th>
              <th>归因结论</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!rows.length"><td colspan="8" class="empty">暂无推荐反馈记录</td></tr>
            <tr v-for="item in rows" :key="item.id">
              <td>{{ item.id }}</td>
              <td>{{ item.querySummary || '-' }}</td>
              <td>{{ item.feedbackType === 'helpful' ? '有帮助' : '无帮助' }}</td>
              <td>{{ item.reasonLabel }}</td>
              <td>{{ item.comment || '-' }}</td>
              <td>{{ item.status }}</td>
              <td>{{ item.rootCause || '-' }}</td>
              <td>
                <button v-if="item.status === 'pending' || item.status === 'processing'" type="button" class="link-btn" @click="openHandle(item)">复核处理</button>
                <button v-if="!item.convertedSample" type="button" class="link-btn" @click="convertSample(item)">转为评测样本</button>
                <span v-else class="done-tag">已入样本库</span>
              </td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <section class="table-card" style="margin-top: 16px;">
      <div class="panel-head"><h3>已入库脱敏评测样本（{{ samples.length }} 条）</h3></div>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>样本ID</th>
              <th>数据集版本</th>
              <th>脱敏查询摘要</th>
              <th>相关性等级 (0-3)</th>
              <th>来源反馈ID</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!samples.length"><td colspan="5" class="empty">暂无评测样本</td></tr>
            <tr v-for="s in samples" :key="s.id">
              <td>{{ s.id }}</td>
              <td>{{ s.datasetVersion }}</td>
              <td>{{ s.querySummary }}</td>
              <td>{{ s.relevanceGrade }}</td>
              <td>{{ s.sourceFeedbackId || '-' }}</td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <div v-if="modalVisible" class="modal-mask" @click.self="modalVisible = false">
      <div class="modal">
        <div class="modal-head"><h3>人工复核反馈 #{{ activeFb?.id }}</h3><button type="button" class="close-btn" @click="modalVisible = false">×</button></div>
        <div class="modal-body">
          <label>流转状态</label>
          <select v-model="handleForm.status">
            <option value="processing">处理中</option>
            <option value="resolved">已解决</option>
            <option value="rejected">不成立</option>
          </select>
          <label>问题归因</label>
          <select v-model="handleForm.rootCause">
            <option value="data_quality">数据质量问题</option>
            <option value="intent_error">意图识别错误</option>
            <option value="taxonomy_error">关键词扩展错误</option>
            <option value="recall_miss">召回遗漏</option>
            <option value="ranking_issue">排序问题</option>
          </select>
          <label>复核结论说明</label>
          <textarea v-model="handleForm.resolutionNote" rows="3"></textarea>
        </div>
        <div class="modal-foot">
          <button type="button" class="default-btn" @click="modalVisible = false">取消</button>
          <button type="button" class="primary-btn" @click="submitHandle">提交结论</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cards-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
.card { padding: 16px 18px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.k { color: #64748b; font-size: 13px; margin-bottom: 8px; }
.v { color: #0f172a; font-size: 22px; font-weight: 700; }
.v.ok { color: #059669; }
.v.warn { color: #d97706; }

.filter-bar { display: flex; gap: 10px; margin-bottom: 16px; padding: 14px 16px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.filter-bar select { padding: 8px 12px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; font-size: 13px; }
.primary-btn { padding: 8px 16px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.default-btn { padding: 8px 16px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; color: #475569; font-size: 13px; }

.table-card { padding-top: 8px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.panel-head { padding: 10px 20px; }
.panel-head h3 { margin: 0; font-size: 15px; }
table th, table td { height: 46px; padding: 0 12px; border-bottom: 1px solid #edf1f5; font-size: 13px; text-align: left; }
table th { background: #f8fafc; font-weight: 600; }
.empty { text-align: center !important; color: #94a3b8 !important; padding: 24px 0 !important; }
.link-btn { border: 0; background: transparent; color: #1677ff; font-size: 12.5px; margin-right: 8px; }
.done-tag { color: #059669; font-size: 12px; }

.modal-mask { position: fixed; inset: 0; z-index: 600; display: flex; align-items: center; justify-content: center; background: rgba(15, 23, 42, 0.36); }
.modal { width: 460px; border-radius: 12px; background: #fff; overflow: hidden; }
.modal-head { display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid #edf1f5; }
.modal-head h3 { margin: 0; font-size: 16px; }
.close-btn { border: 0; background: transparent; font-size: 24px; color: #94a3b8; }
.modal-body { padding: 16px 20px; }
.modal-body label { display: block; margin: 10px 0 6px; font-size: 13px; font-weight: 600; }
.modal-body select, .modal-body textarea { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }
.modal-foot { display: flex; justify-content: flex-end; gap: 10px; padding: 14px 20px; border-top: 1px solid #edf1f5; }
</style>
