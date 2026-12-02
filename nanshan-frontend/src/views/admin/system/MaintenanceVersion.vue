<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../../../api/client'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog } from '../../../utils/appDialog.js'

const { runBatch } = useAbortable()

const versions = ref(null)
const migrations = ref({ available: false, items: [] })
const notices = ref([])
const loading = ref(false)
const errorMsg = ref('')

const noticeModal = ref(false)
const noticeForm = reactive({ title: '', content: '', scope: 'all', status: 'draft' })

const fmtText = (v) => (!v || v === 'unreported' ? '未上报' : v === 'unverified' ? '未验证' : v)
const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const loadData = async () => {
  loading.value = true
  errorMsg.value = ''
  try {
    await runBatch(async (req) => {
      const [v, m, n] = await Promise.all([
        req('/admin/system/versions'),
        req('/admin/system/migrations'),
        req('/admin/system/maintenance')
      ])
      if (v === null || m === null || n === null) return
      versions.value = v
      migrations.value = m
      notices.value = n.list || []
    })
  } catch (err) {
    errorMsg.value = err.message || '版本与迁移台账加载失败'
  } finally {
    loading.value = false
  }
}

const createNotice = async () => {
  try {
    await api('/admin/system/maintenance', { method: 'POST', body: { ...noticeForm } })
    noticeModal.value = false
    Object.assign(noticeForm, { title: '', content: '', scope: 'all', status: 'draft' })
    await loadData()
  } catch (err) {
    await alertDialog(err.message || '创建失败')
  }
}

const setNoticeStatus = async (item, status) => {
  try {
    await api(`/admin/system/maintenance/${item.id}`, { method: 'PATCH', body: { status } })
    await loadData()
  } catch (err) {
    await alertDialog(err.message || '更新失败')
  }
}

onMounted(loadData)
</script>

<template>
  <div class="maintenance-page">
    <div v-if="errorMsg" class="error-banner">
      <span>{{ errorMsg }}</span>
      <button type="button" @click="loadData">重试</button>
    </div>

    <section class="panel">
      <div class="panel-head">
        <h2>各端版本与 Schema 兼容性</h2>
        <button type="button" class="refresh-btn" :disabled="loading" @click="loadData">
          {{ loading ? '刷新中…' : '刷新' }}
        </button>
      </div>
      <div class="version-grid">
        <div class="v-item"><span class="v-label">业务后端版本</span><strong class="v-val">{{ versions?.backend?.version || '未上报' }}</strong></div>
        <div class="v-item"><span class="v-label">构建 Commit</span><strong class="v-val">{{ fmtText(versions?.backend?.commit) }}</strong></div>
        <div class="v-item"><span class="v-label">AI Agent 版本</span><strong class="v-val">{{ fmtText(versions?.aiAgent) }}</strong></div>
        <div class="v-item"><span class="v-label">Chat Worker 版本</span><strong class="v-val">{{ fmtText(versions?.chatWorker) }}</strong></div>
        <div class="v-item"><span class="v-label">Evaluation Worker 版本</span><strong class="v-val">{{ fmtText(versions?.evalWorker) }}</strong></div>
        <div class="v-item"><span class="v-label">管理端构建版本</span><strong class="v-val">{{ fmtText(versions?.adminWeb) }}</strong></div>
        <div class="v-item"><span class="v-label">H5 构建版本</span><strong class="v-val">{{ fmtText(versions?.h5) }}</strong></div>
        <div class="v-item"><span class="v-label">微信小程序版本</span><strong class="v-val">{{ fmtText(versions?.miniapp) }}</strong></div>
        <div class="v-item"><span class="v-label">数据库要求版本</span><strong class="v-val">{{ versions?.requiredSchemaVersion || '未验证' }}</strong></div>
        <div class="v-item"><span class="v-label">数据库实际版本</span><strong class="v-val">{{ fmtText(versions?.actualSchemaVersion) }}</strong></div>
        <div class="v-item">
          <span class="v-label">Schema 兼容状态</span>
          <strong class="v-val" :class="versions?.schemaCompatible ? 'ok' : 'warn'">
            {{
              !versions
                ? '未检测'
                : versions.schemaCompatible
                  ? versions.actualSchemaVersion === 'unverified'
                    ? '结构已校验（未启用迁移台账表）'
                    : '兼容'
                  : '不兼容 / 未验证'
            }}
          </strong>
        </div>
        <div class="v-item"><span class="v-label">构建时间</span><strong class="v-val">{{ fmtText(versions?.buildTime) }}</strong></div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <h2>系统维护公告</h2>
        <button type="button" class="primary-btn" @click="noticeModal = true">+ 新建公告</button>
      </div>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>公告标题</th>
              <th>影响范围</th>
              <th>状态</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!notices.length"><td colspan="5" class="empty">暂无维护公告</td></tr>
            <tr v-for="n in notices" :key="n.id">
              <td><strong>{{ n.title }}</strong></td>
              <td>{{ n.scope }}</td>
              <td>
                <span class="pill" :class="n.status === 'published' ? 'ok' : 'muted'">
                  {{ n.status === 'published' ? '已发布' : n.status === 'draft' ? '草稿' : '已结束' }}
                </span>
              </td>
              <td>{{ fmtTime(n.createdAt) }}</td>
              <td>
                <button v-if="n.status === 'draft'" type="button" class="link-btn" @click="setNoticeStatus(n, 'published')">发布</button>
                <button v-if="n.status === 'published'" type="button" class="link-btn" @click="setNoticeStatus(n, 'ended')">结束</button>
              </td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <section class="panel">
      <div class="panel-head">
        <h2>数据库迁移台账（public.schema_migrations）</h2>
        <span class="note">共 {{ migrations.items?.length || 0 }} 条记录</span>
      </div>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>迁移编号</th>
              <th>迁移名称</th>
              <th>执行状态</th>
              <th>执行时间</th>
              <th>校验和</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading && !migrations.items?.length"><td colspan="5" class="empty">加载中…</td></tr>
            <tr v-else-if="!migrations.available"><td colspan="5" class="empty">当前数据库未初始化 schema_migrations 台账表</td></tr>
            <tr v-else-if="!migrations.items?.length"><td colspan="5" class="empty">暂无迁移记录</td></tr>
            <tr v-for="item in migrations.items" :key="item.version + item.name">
              <td>{{ item.version }}</td>
              <td>{{ item.name }}</td>
              <td><span class="pill" :class="item.ok ? 'ok' : 'fail'">{{ item.ok ? '成功' : '失败' }}</span></td>
              <td>{{ fmtTime(item.appliedAt) }}</td>
              <td>{{ item.checksum || '-' }}</td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <div v-if="noticeModal" class="modal-mask" @click.self="noticeModal = false">
      <div class="modal">
        <div class="modal-head"><h3>新建维护公告</h3><button type="button" class="close-btn" @click="noticeModal = false">×</button></div>
        <div class="modal-body">
          <label>公告标题 *</label>
          <input v-model="noticeForm.title" placeholder="如 AI 模型服务例行升级通知" />
          <label>影响范围</label>
          <select v-model="noticeForm.scope">
            <option value="all">全平台</option>
            <option value="ai_only">仅 AI 推荐/对话模块</option>
          </select>
          <label>公告内容</label>
          <textarea v-model="noticeForm.content" rows="4" placeholder="说明维护时间与影响范围"></textarea>
        </div>
        <div class="modal-foot">
          <button type="button" class="refresh-btn" @click="noticeModal = false">取消</button>
          <button type="button" class="primary-btn" @click="createNotice">保存草稿</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.error-banner { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; padding: 10px 16px; border: 1px solid #fecdd3; border-radius: 8px; background: #fff1f2; color: #be123c; font-size: 13px; }
.panel { margin-bottom: 16px; padding: 18px 0 10px; border: 1px solid #e5ebf3; border-radius: 10px; background: #ffffff; }
.panel-head { display: flex; align-items: center; justify-content: space-between; padding: 0 20px 14px; }
.panel-head h2 { margin: 0; font-size: 15px; color: #1e293b; }
.refresh-btn { padding: 6px 14px; border: 1px solid #dbe2ec; border-radius: 6px; background: #ffffff; color: #334155; font-size: 13px; }
.primary-btn { padding: 6px 14px; border: 0; border-radius: 6px; background: #1677ff; color: #fff; font-size: 13px; }
.note { color: #94a3b8; font-size: 12px; }
.version-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; padding: 0 20px 10px; }
.v-item { padding: 12px 14px; border: 1px solid #edf1f5; border-radius: 8px; background: #f8fafc; }
.v-label { display: block; margin-bottom: 6px; color: #64748b; font-size: 12px; }
.v-val { color: #0f172a; font-size: 14px; }
.v-val.ok { color: #059669; }
.v-val.warn { color: #d97706; }
table th, table td { height: 46px; padding: 0 12px; border-bottom: 1px solid #edf1f5; font-size: 13px; text-align: left; color: #334155; }
table th { background: #f8fafc; color: #1e293b; font-weight: 600; }
.empty { text-align: center !important; color: #94a3b8 !important; padding: 24px 0 !important; }
.pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.pill.ok { background: #ecfdf5; color: #059669; }
.pill.fail { background: #fff1f2; color: #e11d48; }
.pill.muted { background: #f1f5f9; color: #64748b; }
.link-btn { border: 0; background: transparent; color: #1677ff; font-size: 13px; margin-right: 8px; }
.modal-mask { position: fixed; inset: 0; z-index: 600; display: flex; align-items: center; justify-content: center; background: rgba(15, 23, 42, 0.36); }
.modal { width: 460px; border-radius: 12px; background: #fff; overflow: hidden; }
.modal-head { display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid #edf1f5; }
.modal-head h3 { margin: 0; font-size: 16px; }
.close-btn { border: 0; background: transparent; font-size: 24px; color: #94a3b8; }
.modal-body { padding: 16px 20px; }
.modal-body label { display: block; margin: 10px 0 6px; font-size: 13px; font-weight: 600; }
.modal-body input, .modal-body select, .modal-body textarea { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }
.modal-foot { display: flex; justify-content: flex-end; gap: 10px; padding: 14px 20px; border-top: 1px solid #edf1f5; }
</style>
