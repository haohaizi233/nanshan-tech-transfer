<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../../../api/client'
import { requestAdminStepUp } from '../../../utils/adminStepUp'
import { useAbortable } from '../../../api/useAbortable'
import { confirmDialog, alertDialog } from '../../../utils/appDialog.js'

const router = useRouter()
const { run, runBatch } = useAbortable()

const filters = reactive({ keyword: '', roleCode: '', status: '' })
const rows = ref([])
const roles = ref([])
const summary = ref({ total: 0, active: 0, disabled: 0, securityPending: 0 })
const loading = ref(false)
const errorMsg = ref('')

const modalVisible = ref(false)
const modalMode = ref('create')
const saving = ref(false)
const form = reactive({
  userId: null,
  userNoOrId: '',
  roleCode: 'platform_operator',
  department: '',
  dataScope: 'all',
  reason: ''
})

const drawerVisible = ref(false)
const detail = ref(null)
const detailLoading = ref(false)

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '从未登录')

const loadAll = async () => {
  loading.value = true
  errorMsg.value = ''
  try {
    await runBatch(async (req) => {
      const [adm, r] = await Promise.all([
        req('/admin/system/administrators', {
          params: {
            keyword: filters.keyword.trim(),
            roleCode: filters.roleCode,
            status: filters.status
          }
        }),
        req('/admin/system/roles')
      ])
      if (adm === null || r === null) return
      rows.value = adm.list || []
      summary.value = adm.summary || summary.value
      roles.value = r.list || []
    })
  } catch (err) {
    errorMsg.value = err.message || '管理员列表加载失败'
  } finally {
    loading.value = false
  }
}

const reset = () => {
  filters.keyword = ''
  filters.roleCode = ''
  filters.status = ''
  loadAll()
}

const openCreate = () => {
  modalMode.value = 'create'
  Object.assign(form, {
    userId: null,
    userNoOrId: '',
    roleCode: roles.value[1]?.code || 'platform_operator',
    department: '',
    dataScope: 'all',
    reason: ''
  })
  modalVisible.value = true
}

const openEdit = (item) => {
  modalMode.value = 'edit'
  Object.assign(form, {
    userId: item.userId,
    userNoOrId: item.userNo,
    roleCode: item.roleCode,
    department: item.department === '-' ? '' : item.department,
    dataScope: item.dataScope || 'all',
    reason: ''
  })
  modalVisible.value = true
}

const submitForm = async () => {
  saving.value = true
  try {
    if (modalMode.value === 'create') {
      const targetRes = String(form.userNoOrId || '').trim()
      const { stepUpGrant } = await requestAdminStepUp({
        purpose: 'admin_grant',
        targetResource: targetRes,
        title: '新增管理员二次认证',
        description: `正在为账号 ${targetRes} 授予后台角色 ${form.roleCode}，请完成二次身份认证。`,
        requestPayload: { roleCode: form.roleCode, dataScope: form.dataScope }
      })
      await api('/admin/system/administrators', {
        method: 'POST',
        headers: { 'X-Step-Up-Grant': stepUpGrant },
        body: { ...form }
      })
    } else {
      const { stepUpGrant } = await requestAdminStepUp({
        purpose: 'admin_update',
        targetResource: String(form.userId),
        title: '修改管理员授权二次认证',
        description: `正在变更管理员 ${form.userNoOrId || form.userId} 的角色/范围，请完成二次身份认证。`,
        requestPayload: { roleCode: form.roleCode, dataScope: form.dataScope }
      })
      await api(`/admin/system/administrators/${form.userId}`, {
        method: 'PATCH',
        headers: { 'X-Step-Up-Grant': stepUpGrant },
        body: {
          roleCode: form.roleCode,
          department: form.department,
          dataScope: form.dataScope,
          reason: form.reason
        }
      })
    }
    modalVisible.value = false
    await loadAll()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '保存失败')
  } finally {
    saving.value = false
  }
}

const toggleStatus = async (item) => {
  const isEnable = item.status === 'disabled'
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: isEnable ? 'admin_enable' : 'admin_disable',
      targetResource: String(item.userId),
      title: isEnable ? '启用管理员二次认证' : '停用管理员二次认证',
      description: isEnable
        ? `确认重新启用管理员「${item.displayName}」的后台访问权限？`
        : `确认停用管理员「${item.displayName}」的后台访问权限？停用后其现有会话将立即失效。`
    })
    await api(`/admin/system/administrators/${item.userId}/${isEnable ? 'enable' : 'disable'}`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant },
      body: isEnable ? {} : { reason: '管理员后台停用' }
    })
    await loadAll()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '操作失败')
  }
}

const revokeSessions = async (item) => {
  try {
    const { stepUpGrant } = await requestAdminStepUp({
      purpose: 'admin_revoke_sessions',
      targetResource: String(item.userId),
      title: '强制下线二次认证',
      description: `确认强制下线「${item.displayName}」的所有有效会话？`
    })
    await api(`/admin/system/administrators/${item.userId}/revoke-sessions`, {
      method: 'POST',
      headers: { 'X-Step-Up-Grant': stepUpGrant }
    })
    await alertDialog('已强制下线该管理员全部会话')
    await loadAll()
  } catch (err) {
    if (!err?.cancelled) await alertDialog(err.message || '操作失败')
  }
}

const openDetail = async (item) => {
  drawerVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    const data = await run(`/admin/system/administrators/${item.userId}`)
    if (data !== null) detail.value = data
  } catch (err) {
    detail.value = { error: err.message || '加载失败' }
  } finally {
    detailLoading.value = false
  }
}

const goLogs = (userId) => {
  router.push({ path: '/admin/logs', query: { actorUserId: String(userId) } })
}

onMounted(loadAll)
</script>

<template>
  <div class="admin-mgmt">
    <section class="cards-grid">
      <div class="card"><div class="k">管理员总数</div><div class="v">{{ summary.total }}</div></div>
      <div class="card"><div class="k">启用管理员</div><div class="v ok">{{ summary.active }}</div></div>
      <div class="card"><div class="k">已停用管理员</div><div class="v">{{ summary.disabled }}</div></div>
      <div class="card"><div class="k">待完善安全设置</div><div class="v warn">{{ summary.securityPending }}</div></div>
    </section>

    <section class="filter-bar">
      <input v-model="filters.keyword" class="kw" placeholder="搜索管理员编号或姓名" @keyup.enter="loadAll" />
      <select v-model="filters.roleCode" class="sel">
        <option value="">全部角色</option>
        <option v-for="r in roles" :key="r.code" :value="r.code">{{ r.name }}</option>
      </select>
      <select v-model="filters.status" class="sel">
        <option value="">全部状态</option>
        <option value="active">启用</option>
        <option value="disabled">已停用</option>
      </select>
      <button type="button" class="primary-btn" @click="loadAll">查询</button>
      <button type="button" class="default-btn" @click="reset">重置</button>
      <button type="button" class="primary-btn" @click="openCreate">+ 新增授权</button>
    </section>

    <div v-if="errorMsg" class="error-banner">{{ errorMsg }}</div>

    <section class="table-card">
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>管理员编号</th>
              <th>姓名</th>
              <th>所属部门</th>
              <th>角色</th>
              <th>数据范围</th>
              <th>安全手机</th>
              <th>安全邮箱</th>
              <th>最近登录</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading && !rows.length"><td colspan="10" class="empty">加载中…</td></tr>
            <tr v-else-if="!rows.length"><td colspan="10" class="empty">暂无管理员记录</td></tr>
            <tr v-for="item in rows" :key="item.userId">
              <td>{{ item.userNo }}</td>
              <td><strong>{{ item.displayName }}</strong></td>
              <td>{{ item.department }}</td>
              <td>{{ item.roleName }}</td>
              <td>{{ item.dataScope === 'all' ? '全平台' : item.dataScope === 'org' ? '所属机构' : '仅本人' }}</td>
              <td>{{ item.maskedPhone }}</td>
              <td>{{ item.maskedEmail }}</td>
              <td>{{ fmtTime(item.lastLoginAt) }}</td>
              <td>
                <span class="pill" :class="item.status === 'active' ? 'ok' : 'off'">
                  {{ item.status === 'active' ? '启用' : '已停用' }}
                </span>
              </td>
              <td>
                <button type="button" class="link-btn" @click="openDetail(item)">查看</button>
                <button type="button" class="link-btn" @click="openEdit(item)">编辑</button>
                <button type="button" class="link-btn" @click="toggleStatus(item)">
                  {{ item.status === 'active' ? '停用' : '启用' }}
                </button>
                <button type="button" class="link-btn warn" @click="revokeSessions(item)">强退</button>
              </td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>

    <div v-if="modalVisible" class="modal-mask" @click.self="modalVisible = false">
      <div class="modal">
        <div class="modal-head">
          <h3>{{ modalMode === 'create' ? '授予后台管理员权限' : '编辑管理员授权' }}</h3>
          <button type="button" class="close-btn" @click="modalVisible = false">×</button>
        </div>
        <div class="modal-body">
          <label>目标用户编号或 ID *</label>
          <input v-model="form.userNoOrId" :disabled="modalMode === 'edit'" placeholder="如 U202600001 或用户 ID" />
          <label>分配后台角色 *</label>
          <select v-model="form.roleCode">
            <option v-for="r in roles" :key="r.code" :value="r.code">{{ r.name }} ({{ r.code }})</option>
          </select>
          <label>所属部门</label>
          <input v-model="form.department" placeholder="如 平台运营部" />
          <label>数据范围</label>
          <select v-model="form.dataScope">
            <option value="all">全平台数据</option>
            <option value="org">所属机构数据</option>
            <option value="self">仅本人数据</option>
          </select>
          <label>授权/变更原因 *</label>
          <input v-model="form.reason" placeholder="必填，将记入安全审计日志" />
        </div>
        <div class="modal-foot">
          <button type="button" class="default-btn" @click="modalVisible = false">取消</button>
          <button type="button" class="primary-btn" :disabled="saving" @click="submitForm">
            {{ saving ? '提交中…' : '确认提交' }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="drawerVisible" class="drawer-mask" @click.self="drawerVisible = false">
      <aside class="drawer">
        <div class="drawer-head">
          <h3>管理员详情</h3>
          <button type="button" class="close-btn" @click="drawerVisible = false">×</button>
        </div>
        <div class="drawer-body">
          <p v-if="detailLoading" class="empty">加载中…</p>
          <template v-else-if="detail && !detail.error">
            <div class="kv"><span>账号编号</span><strong>{{ detail.userNo }}</strong></div>
            <div class="kv"><span>姓名</span><strong>{{ detail.displayName }}</strong></div>
            <div class="kv"><span>角色</span><strong>{{ detail.roleName }} ({{ detail.roleCode }})</strong></div>
            <div class="kv"><span>会话版本</span><strong>v{{ detail.sessionVersion }}</strong></div>
            <div class="kv"><span>授权原因</span><strong>{{ detail.grantReason || '-' }}</strong></div>
            <div class="kv"><span>安全手机 / 邮箱</span><strong>{{ detail.maskedPhone }} / {{ detail.maskedEmail }}</strong></div>
            <div class="actions-row">
              <button type="button" class="primary-btn" @click="goLogs(detail.userId)">查看 TA 的操作日志</button>
            </div>
            <h4>近期登录会话</h4>
            <div v-for="s in detail.sessions" :key="s.sid" class="sess-item">
              <span>{{ s.sid }}…</span>
              <span>{{ s.status }}</span>
              <span>{{ fmtTime(s.createdAt) }}</span>
            </div>
          </template>
        </div>
      </aside>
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

.filter-bar { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; padding: 14px 16px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
.kw { flex: 1; min-width: 220px; padding: 8px 12px; border: 1px solid #dbe2ec; border-radius: 7px; font-size: 13px; }
.sel { padding: 8px 12px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; font-size: 13px; }
.primary-btn { padding: 8px 14px; border: 0; border-radius: 7px; background: #1677ff; color: #fff; font-size: 13px; }
.default-btn { padding: 8px 14px; border: 1px solid #dbe2ec; border-radius: 7px; background: #fff; color: #475569; font-size: 13px; }
.error-banner { margin-bottom: 16px; padding: 10px 16px; border-radius: 8px; background: #fff1f2; color: #be123c; font-size: 13px; }

.table-card { padding-top: 8px; border: 1px solid #e5ebf3; border-radius: 10px; background: #fff; }
table th, table td { height: 48px; padding: 0 12px; border-bottom: 1px solid #edf1f5; font-size: 13px; text-align: left; }
table th { background: #f8fafc; font-weight: 600; }
.empty { text-align: center !important; color: #94a3b8 !important; padding: 28px 0 !important; }
.pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.pill.ok { background: #ecfdf5; color: #059669; }
.pill.off { background: #fff1f2; color: #e11d48; }
.link-btn { border: 0; background: transparent; color: #1677ff; font-size: 12.5px; margin-right: 8px; }
.link-btn.warn { color: #d97706; }

.modal-mask, .drawer-mask { position: fixed; inset: 0; z-index: 600; display: flex; align-items: center; justify-content: center; background: rgba(15, 23, 42, 0.36); }
.drawer-mask { justify-content: flex-end; }
.modal { width: 480px; max-width: 92vw; border-radius: 12px; background: #fff; overflow: hidden; }
.modal-head, .drawer-head { display: flex; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid #edf1f5; }
.modal-head h3, .drawer-head h3 { margin: 0; font-size: 16px; }
.close-btn { border: 0; background: transparent; font-size: 24px; color: #94a3b8; }
.modal-body { padding: 16px 20px; }
.modal-body label { display: block; margin: 10px 0 6px; font-size: 13px; font-weight: 600; color: #334155; }
.modal-body input, .modal-body select { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #dbe2ec; border-radius: 6px; font-size: 13px; }
.modal-foot { display: flex; justify-content: flex-end; gap: 10px; padding: 14px 20px; border-top: 1px solid #edf1f5; }

.drawer { width: 480px; max-width: 92vw; height: 100%; background: #fff; display: flex; flex-direction: column; }
.drawer-body { flex: 1; overflow-y: auto; padding: 18px 22px; }
.kv { display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid #f1f5f9; font-size: 13px; }
.kv span { color: #64748b; }
.actions-row { margin: 16px 0; }
.sess-item { display: flex; justify-content: space-between; padding: 8px 10px; margin-bottom: 6px; border-radius: 6px; background: #f8fafc; font-size: 12.5px; }
</style>
