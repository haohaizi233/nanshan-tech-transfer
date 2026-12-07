<script setup>
import { formatDemandBudget } from '../../utils/demand-budget.mjs'
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../../api/client'
import { useAbortable } from '../../api/useAbortable'
import { fetchCachedQuery, invalidateQueryTags } from '../../api/adminQueryCache'
import { useAdminPageLifecycle } from '../../composables/useAdminPageLifecycle.js'
import { useFormOptionsLoader } from '../../composables/useFormOptionsLoader.js'
import { dispatchAdminNotificationRefresh } from '../../utils/adminEvents.js'

defineOptions({ name: 'RequirementView' })
import { resolveContentFormActions } from '../../utils/contentFormActions.js'
import { confirmDialog, alertDialog } from '../../utils/appDialog.js'
import { validatePhone } from '../../utils/contactValidation.js'
import { useAuthStore } from '../../stores/auth.js'
import { reconcileAdminRow, removeAdminRow } from '../../utils/adminRowRefresh.js'

const router = useRouter()
const authStore = useAuthStore()
const abortable = useAbortable()
const listChannel = abortable.createChannel('list')
const detailChannel = abortable.createChannel('detail')
const editChannel = abortable.createChannel('edit')
const optionsChannel = abortable.createChannel('options')

const statusOptions = [
  { value: 'draft', label: '草稿' },
  { value: 'pending_review', label: '待审核' },
  { value: 'published', label: '已发布' },
  { value: 'matched', label: '对接中' },
  { value: 'closed', label: '已关闭' },
  { value: 'cancelled', label: '已取消' },
  { value: 'rejected', label: '已驳回' }
]

const statusClassMap = {
  draft: 'draft',
  pending_review: 'pending',
  published: 'published',
  matched: 'matched',
  closed: 'closed',
  cancelled: 'cancelled',
  rejected: 'rejected'
}

const getStatusClass = status => statusClassMap[status] || 'draft'
const fmtTime = v => (v ? String(v).replace('T', ' ').slice(0, 16) : '-')
const getBudget = formatDemandBudget
const getSubmitter = item => item.submitterName || item.submitterUserNo || '-'

const filters = reactive({ keyword: '', status: '', categoryCode: '' })
const appliedFilters = reactive({ keyword: '', status: '', categoryCode: '' })
const categoryOptions = ref([])
const formCategories = ref([])
const ownerUsers = ref([])
const organizations = ref([])
const currentUser = computed(() => authStore.user || {})
const isPlatformAdmin = computed(() => (authStore.user?.roles || []).includes('admin'))

const loading = ref(false)
const loadError = ref('')
const tableData = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(10)

const fetchList = async ({ background = false } = {}) => {
  const guard = lifecycle.beginRequest('list')
  if (!background) {
    loading.value = true
    loadError.value = ''
  }
  try {
    const res = await listChannel.runDetailed('/admin/demands', {
      params: {
        page: currentPage.value,
        pageSize: pageSize.value,
        keyword: appliedFilters.keyword.trim(),
        status: appliedFilters.status,
        categoryCode: appliedFilters.categoryCode
      }
    })
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      if (!background) {
        tableData.value = []
        total.value = 0
        loadError.value = res.error?.message || '加载失败'
      }
      return
    }
    const data = res.data || {}
    tableData.value = data.list || []
    total.value = data.total || 0
    lifecycle.markLoaded()
  } finally {
    if (!background && lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      loading.value = false
    }
  }
}

const applyDemandRow = (updated, { created = false } = {}) => {
  const result = reconcileAdminRow(tableData.value, updated, {
    filters: appliedFilters,
    keywordFields: ['title', 'orgName'],
    page: currentPage.value,
    pageSize: pageSize.value,
    created,
  })
  tableData.value = result.rows
  total.value = Math.max(0, total.value + result.totalDelta)
  if (currentPage.value > totalPages.value) currentPage.value = totalPages.value
  return currentPage.value > 1 && tableData.value.length === 0 && total.value > 0
}

const refreshDemandRow = async (id, options = {}) => {
  try {
    const updated = await api(`/admin/demands/${id}`)
    Object.assign(updated, options.fields || {})
    if (applyDemandRow(updated, options)) await fetchList()
  } catch (err) {
    if (err.status === 404) {
      const existed = tableData.value.some(row => String(row.id) === String(id))
      tableData.value = removeAdminRow(tableData.value, id)
      if (existed) total.value = Math.max(0, total.value - 1)
      if (currentPage.value > totalPages.value) currentPage.value = totalPages.value
      if (currentPage.value > 1 && tableData.value.length === 0 && total.value > 0) await fetchList()
      return
    }
    loadError.value = `记录已保存，但列表行刷新失败：${err.message || '请稍后重试'}`
  }
}

const loadCategoryOptions = async () => {
  try {
    const data = await fetchCachedQuery('/admin/demand-categories', {
      ttlMs: 300_000,
      tags: ['categories'],
    })
    const list = Array.isArray(data) ? data : []
    formCategories.value = list
    categoryOptions.value = list
      .filter((item) => item && item.code && item.name)
      .map((item) => ({ code: item.code, name: item.name }))
  } catch {
    formCategories.value = []
    categoryOptions.value = []
  }
}

const ownerUserQuery = ref('')
const ownerUsersTotal = ref(0)
const ownerUsersSearching = ref(false)

const fetchOwnerUsers = async (keyword = '') => {
  const res = await optionsChannel.runDetailed('/admin/users', {
    params: { page: 1, pageSize: 200, status: 'active', keyword: keyword.trim() || undefined },
  })
  if (res.status === 'aborted' || res.status === 'stale') return null
  if (res.status !== 'ok') {
    throw res.error || new Error('加载用户选项失败')
  }
  const data = res.data || {}
  ownerUsersTotal.value = data.total || (data.list || []).length
  ownerUsers.value = data.list || []
  return ownerUsers.value
}

const searchOwnerUsers = async (keyword = ownerUserQuery.value) => {
  ownerUsersSearching.value = true
  try {
    await fetchOwnerUsers(keyword)
  } catch {
    // 保留已有选项
  } finally {
    ownerUsersSearching.value = false
  }
}

const formOptionsLoader = useFormOptionsLoader({
  invalidateTags: ['users', 'organizations'],
  loader: async () => {
    const [usersRes, orgsData] = await Promise.all([
      fetchOwnerUsers(ownerUserQuery.value),
      fetchCachedQuery('/admin/content-organizations', {
        ttlMs: 120_000,
        tags: ['organizations'],
      }),
    ])
    if (usersRes === null) {
      throw new Error('选项加载已取消')
    }
    organizations.value = orgsData || []
  },
})

const ensureFormOptions = () => formOptionsLoader.ensureLoaded()

const lifecycle = useAdminPageLifecycle({
  name: 'RequirementView',
  staleMs: 30_000,
  invalidateTags: ['demands', 'categories'],
  onLoad: () => Promise.all([fetchList(), loadCategoryOptions()]),
  onRevalidate: () => fetchList({ background: true }),
  onDeactivateCleanup: ({ securityReset } = {}) => {
    formVisible.value = false
    detailVisible.value = false
    auditVisible.value = false
    detailId.value = ''
    detail.value = null
    detailLoading.value = false
    detailError.value = ''
    auditItem.value = null
    auditReason.value = ''
    auditError.value = ''
    auditSubmitting.value = false
    listChannel.abort()
    detailChannel.abort()
    editChannel.abort()
    optionsChannel.abort()
    if (securityReset) {
      tableData.value = []
      total.value = 0
      loadError.value = ''
      ownerUsers.value = []
      organizations.value = []
    }
  },
})

const handleSearch = () => {
  Object.assign(appliedFilters, filters)
  currentPage.value = 1
  fetchList()
}

const handleReset = () => {
  Object.assign(filters, { keyword: '', status: '', categoryCode: '' })
  Object.assign(appliedFilters, { keyword: '', status: '', categoryCode: '' })
  currentPage.value = 1
  fetchList()
}

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

const visiblePages = computed(() => {
  const pages = totalPages.value
  if (pages <= 7) {
    return Array.from({ length: pages }, (_, index) => index + 1)
  }
  if (currentPage.value <= 4) {
    return [1, 2, 3, 4, 5, '...', pages]
  }
  return [1, '...', currentPage.value - 1, currentPage.value, currentPage.value + 1, '...', pages]
})

const changePage = page => {
  if (page === '...' || page < 1 || page > totalPages.value || page === currentPage.value) return
  currentPage.value = page
  fetchList()
}

const handlePageSizeChange = () => {
  currentPage.value = 1
  fetchList()
}

const detailVisible = ref(false)
const detailId = ref('')
const detailLoading = ref(false)
const detailError = ref('')
const detail = ref(null)

const openDetail = async item => {
  const guard = lifecycle.beginRequest('detail')
  detailId.value = item.id
  detailVisible.value = true
  detailLoading.value = true
  detailError.value = ''
  detail.value = null
  try {
    const res = await detailChannel.runDetailed('/admin/demands/' + item.id)
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      detailError.value = res.error?.message || '加载失败'
      return
    }
    detail.value = res.data
  } finally {
    if (lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      detailLoading.value = false
    }
  }
}

const goDetailPage = id => {
  router.push('/admin/requirements/' + id)
}

const auditVisible = ref(false)
const auditItem = ref(null)
const auditReason = ref('')
const auditSubmitting = ref(false)
const auditError = ref('')

const formVisible = ref(false)
const formMode = ref('create')
const formLoading = ref(false)
const formSaving = ref(false)
const formError = ref('')
const editingId = ref(null)
const formStatus = ref('')
const demandForm = reactive({ title: '', description: '', region: '', orgId: '', ownerUserId: '', categoryId: '', orgName: '', categoryName: '', coopModeText: '', budgetMinWan: '', budgetMaxWan: '', budgetNegotiable: false, contactName: '', contactPhone: '', tagsText: '', version: null })
const formActions = computed(() => resolveContentFormActions({
  kind: 'demand',
  isPlatformAdmin: isPlatformAdmin.value,
  formMode: formMode.value,
  status: formStatus.value,
}))
const belongsToOrg = (user, orgId) => {
  const id = Number(orgId)
  if ((user.organizationMemberships || []).some(m => Number(m.orgId) === id && m.status === 'active')) return true
  return Number(user.orgId) === id
}
const primaryAdminOrgId = () => {
  const memberships = currentUser.value.organizationMemberships || []
  const admin = memberships.find(m => m.role === 'admin' && m.status === 'active')
  return admin?.orgId || currentUser.value.orgId || ''
}
const usersForSelectedOrg = computed(() => ownerUsers.value.filter(user => belongsToOrg(user, demandForm.orgId)))
const adminOrgLabel = computed(() => {
  const memberships = currentUser.value.organizationMemberships || []
  const matched = memberships.find(m => Number(m.orgId) === Number(demandForm.orgId))
  const admin = matched || memberships.find(m => m.role === 'admin' && m.status === 'active')
  return admin?.orgName || currentUser.value.orgName || '当前登录机构'
})

const splitText = value => String(value || '').split(/[，,\n]/).map(x => x.trim()).filter(Boolean)
const resetDemandForm = () => Object.assign(demandForm, { title: '', description: '', region: '', orgId: '', ownerUserId: '', categoryId: '', orgName: '', categoryName: '', coopModeText: '', budgetMinWan: '', budgetMaxWan: '', budgetNegotiable: false, contactName: '', contactPhone: '', tagsText: '', version: null })
const openCreate = () => {
  ensureFormOptions()
  formMode.value = 'create'; editingId.value = null; formStatus.value = ''; formError.value = ''; resetDemandForm()
  if (!isPlatformAdmin.value) {
    demandForm.orgId = primaryAdminOrgId()
    demandForm.ownerUserId = currentUser.value.userId || ''
  }
  formVisible.value = true
}
const openEdit = async item => {
  ensureFormOptions()
  resetDemandForm(); formMode.value = 'edit'; editingId.value = item.id; formStatus.value = item.status || ''; formError.value = ''; formLoading.value = true; formVisible.value = true
  const guard = lifecycle.beginRequest('edit')
  try {
    const res = await editChannel.runDetailed(`/admin/demands/${item.id}`)
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      formError.value = res.error?.message || '加载需求详情失败'
      return
    }
    const data = res.data
    if (!data) return
    formStatus.value = data.status || formStatus.value
    Object.assign(demandForm, { title: data.title || '', description: data.description || '', region: data.region || '', orgId: data.orgId || '', ownerUserId: data.ownerUserId || '', categoryId: data.categoryId || '', orgName: data.orgName || '', categoryName: data.categoryName || '', coopModeText: (data.coopMode || []).join('，'), budgetMinWan: data.budgetMinWan ?? '', budgetMaxWan: data.budgetMaxWan ?? '', budgetNegotiable: Boolean(data.budgetNegotiable), contactName: data.contactName || '', contactPhone: data.contactPhone || '', tagsText: (data.tags || []).join('，'), version: data.version })
  } finally {
    if (lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      formLoading.value = false
    }
  }
}
const claimOrganization = async item => {
  const ok = await confirmDialog({
    title: '归属机构',
    message: '确认将该历史需求归属到当前机构？归属后将由本机构统一管理。',
    confirmText: '确认归属',
    tone: 'primary',
  })
  if (!ok) return
  try {
    await api(`/admin/demands/${item.id}/claim-organization`, { method: 'POST', body: { version: item.version } })
    await refreshDemandRow(item.id, { fields: { pendingOrgAssignment: false } })
  } catch (err) { loadError.value = err.message || '归属机构失败' }
}

const closeDemand = async item => {
  const ok = await confirmDialog({
    title: '关闭需求',
    message: '确认关闭该需求？关闭后将不再对外展示。',
    confirmText: '确认关闭',
    tone: 'danger',
  })
  if (!ok) return
  try {
    await api(`/admin/demands/${item.id}/close`, { method: 'POST', body: { version: item.version } })
    await refreshDemandRow(item.id)
  } catch (err) {
    await alertDialog({ title: '关闭失败', message: err.message || '请稍后重试' })
  }
}

const saveDemand = async (saveAction = null) => {
  const actions = formActions.value
  if (saveAction === 'draft' && !actions.canSaveDraft) { formError.value = '当前状态不能保存为草稿'; return }
  if (saveAction === 'submit' && !actions.canSubmit) { formError.value = '当前状态不能提交审核'; return }
  if (saveAction === 'publish' && !actions.canPublish) { formError.value = '当前状态不能直接发布'; return }
  if (saveAction == null && !actions.canSaveContent) { formError.value = '当前状态不能保存'; return }
  if (formMode.value === 'create' && !demandForm.categoryId) { formError.value = '请选择需求分类'; return }
  if (formMode.value === 'create' && isPlatformAdmin.value && (!demandForm.orgId || !demandForm.ownerUserId)) { formError.value = '请依次选择分类、所属机构和归属用户'; return }
  if (formMode.value === 'create' && !isPlatformAdmin.value && !demandForm.orgId) { formError.value = '未绑定可管理的机构'; return }
  if (!demandForm.title.trim() || !demandForm.description.trim()) { formError.value = '请填写需求标题和需求描述'; return }
  const phoneCheck = validatePhone(demandForm.contactPhone, { required: false, label: '联系电话' })
  if (!phoneCheck.ok) { formError.value = phoneCheck.message; return }
  formSaving.value = true; formError.value = ''
  try {
    const body = { title: demandForm.title.trim(), description: demandForm.description.trim(), budgetNegotiable: demandForm.budgetNegotiable }
    if (saveAction) body.saveAction = saveAction
    if (demandForm.categoryId) body.categoryId = Number(demandForm.categoryId)
    if (demandForm.orgId) body.orgId = Number(demandForm.orgId)
    if (isPlatformAdmin.value && demandForm.ownerUserId) body.ownerUserId = Number(demandForm.ownerUserId)
    const optionalTextFields = { region: demandForm.region, categoryName: demandForm.categoryName, contactName: demandForm.contactName, contactPhone: phoneCheck.value }
    if (isPlatformAdmin.value) optionalTextFields.orgName = demandForm.orgName
    Object.entries(optionalTextFields).forEach(([key, value]) => { if (value.trim()) body[key] = value.trim() })
    if (demandForm.coopModeText.trim()) body.coopMode = splitText(demandForm.coopModeText)
    if (demandForm.tagsText.trim()) body.tags = splitText(demandForm.tagsText)
    if (demandForm.budgetMinWan !== '') body.budgetMinWan = Number(demandForm.budgetMinWan)
    if (demandForm.budgetMaxWan !== '') body.budgetMaxWan = Number(demandForm.budgetMaxWan)
    const created = formMode.value === 'create'
    let saved
    if (created) {
      saved = await api('/admin/demands', { method: 'POST', body })
    } else {
      body.version = demandForm.version
      await api(`/admin/demands/${editingId.value}`, { method: 'PATCH', body })
      saved = { id: editingId.value }
    }
    formVisible.value = false
    invalidateQueryTags(['demands', 'dashboard'])
    dispatchAdminNotificationRefresh('demand-saved')
    await refreshDemandRow(saved.id, { created })
  } catch (err) { formError.value = err.message || '保存需求失败' } finally { formSaving.value = false }
}

const openAudit = item => {
  auditItem.value = item
  auditReason.value = ''
  auditError.value = ''
  auditVisible.value = true
}

const closeAudit = () => {
  if (auditSubmitting.value) return
  auditVisible.value = false
}

const submitApprove = async () => {
  if (!auditItem.value || auditSubmitting.value) return
  auditSubmitting.value = true
  auditError.value = ''
  try {
    await api(`/admin/demands/${auditItem.value.id}/approve`, {
      method: 'POST',
      body: { version: auditItem.value.version }
    })
    auditVisible.value = false
    invalidateQueryTags(['demands', 'dashboard'])
    dispatchAdminNotificationRefresh('demand-reviewed')
    await refreshDemandRow(auditItem.value.id)
  } catch (err) {
    auditError.value = err.message || '操作失败'
  } finally {
    auditSubmitting.value = false
  }
}

const submitReject = async () => {
  if (!auditItem.value || auditSubmitting.value) return
  if (!auditReason.value.trim()) {
    auditError.value = '请填写驳回原因'
    return
  }
  auditSubmitting.value = true
  auditError.value = ''
  try {
    await api(`/admin/demands/${auditItem.value.id}/reject`, {
      method: 'POST',
      body: { version: auditItem.value.version, reason: auditReason.value.trim() }
    })
    auditVisible.value = false
    invalidateQueryTags(['demands', 'dashboard'])
    dispatchAdminNotificationRefresh('demand-reviewed')
    await refreshDemandRow(auditItem.value.id)
  } catch (err) {
    auditError.value = err.message || '操作失败'
  } finally {
    auditSubmitting.value = false
  }
}
</script>

<template>
  <div class="requirement-page">

    <section class="filter-card">

      <div class="filters">

        <div class="filter-item keyword">
          <label>关键词</label>
          <input
            v-model="filters.keyword"
            placeholder="请输入需求标题、编号或机构"
            @keyup.enter="handleSearch"
          />
        </div>

        <div class="filter-item">
          <label>状态</label>
          <select v-model="filters.status" @change="handleSearch">
            <option value="">全部</option>
            <option v-for="item in statusOptions" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
        </div>

        <div class="filter-item">
          <label>分类</label>
          <select v-model="filters.categoryCode" @change="handleSearch">
            <option value="">全部分类</option>
            <option v-for="item in categoryOptions" :key="item.code" :value="item.code">
              {{ item.name }}
            </option>
          </select>
        </div>

        <div class="actions">
          <button class="primary-btn" @click="openCreate">新增需求</button>
          <button class="primary-btn" @click="handleSearch">查询</button>
          <button class="default-btn" @click="handleReset">重置</button>
        </div>

      </div>

    </section>


    <section class="table-card">

      <SmartTable>
      <table>

        <thead>
          <tr>
            <th>ID</th>
            <th>需求标题</th>
            <th>分类</th>
            <th>所属机构</th>
            <th>地区</th>
            <th>预算</th>
            <th>状态</th>
            <th>提交人</th>
            <th>创建时间</th>
            <th>操作</th>
          </tr>
        </thead>

        <tbody>

          <tr v-if="loading">
            <td colspan="10" class="empty">加载中…</td>
          </tr>

          <tr v-else-if="loadError">
            <td colspan="10" class="error-cell">
              <span>{{ loadError }}</span>
              <button class="retry-btn" @click="fetchList">重试</button>
            </td>
          </tr>

          <template v-else>

            <tr v-for="item in tableData" :key="item.id">
              <td class="ellipsis-cell" :title="item.id">{{ item.id }}</td>
              <td class="title-cell" :title="item.title">{{ item.title }}</td>
              <td>{{ item.categoryName || '-' }}</td>
              <td class="ellipsis-cell" :title="item.orgName">{{ item.orgName || '-' }}</td>
              <td>{{ item.region || '-' }}</td>
              <td>{{ getBudget(item) }}</td>
              <td>
                <span class="status" :class="getStatusClass(item.status)">
                  <i></i>
                  {{ item.statusLabel || item.status }}
                </span>
              </td>
              <td>{{ getSubmitter(item) }}</td>
              <td>{{ fmtTime(item.createdAt) }}</td>
              <td>
                <div class="operation">
                  <button @click="openEdit(item)">编辑</button>
                  <span>|</span>
                  <template v-if="item.pendingOrgAssignment">
                    <button @click="claimOrganization(item)">归属本机构</button>
                    <span>|</span>
                  </template>
                  <button @click="openDetail(item)">查看</button>
                  <template v-if="item.status === 'published' || item.status === 'matched'">
                    <span>|</span>
                    <button class="close-btn" @click="closeDemand(item)">关闭</button>
                  </template>
                  <template v-if="isPlatformAdmin && item.status === 'pending_review'">
                    <span>|</span>
                    <button @click="openAudit(item)">审核</button>
                  </template>
                </div>
              </td>
            </tr>

            <tr v-if="tableData.length === 0">
              <td colspan="10" class="empty">暂无符合条件的需求</td>
            </tr>

          </template>

        </tbody>

      </table>
      </SmartTable>


      <div class="pagination">

        <span>共 {{ total }} 条</span>

        <select v-model="pageSize" @change="handlePageSizeChange">
          <option :value="10">10条/页</option>
          <option :value="20">20条/页</option>
        </select>

        <button type="button" :disabled="currentPage === 1" @click="changePage(currentPage - 1)">‹</button>

        <template v-for="(page, index) in visiblePages" :key="`${page}-${index}`">
          <span v-if="page === '...'">...</span>
          <button v-else type="button" :class="{ active: currentPage === page }" @click="changePage(page)">
            {{ page }}
          </button>
        </template>

        <button type="button" :disabled="currentPage === totalPages" @click="changePage(currentPage + 1)">›</button>

      </div>

    </section>


    <BaseModal :visible="detailVisible" title="需求详情" size="lg" @close="detailVisible = false">
      <div v-if="detailLoading" class="modal-tip">加载中…</div>
      <div v-else-if="detailError" class="modal-error">
        <span>{{ detailError }}</span>
        <button @click="openDetail({ id: detailId })">重试</button>
      </div>
      <template v-else-if="detail">
        <div class="detail-head">
          <h4>{{ detail.title }}</h4>
          <span class="status" :class="getStatusClass(detail.status)">
            <i></i>
            {{ detail.statusLabel || detail.status }}
          </span>
        </div>

        <div class="info-grid">
          <div class="info-item">
            <label>需求编号</label>
            <span>{{ detail.id }}</span>
          </div>
          <div class="info-item">
            <label>分类</label>
            <span>{{ detail.categoryName || '-' }}</span>
          </div>
          <div class="info-item">
            <label>所属机构</label>
            <span>{{ detail.orgName || '-' }}</span>
          </div>
          <div class="info-item">
            <label>地区</label>
            <span>{{ detail.region || '-' }}</span>
          </div>
          <div class="info-item">
            <label>预算</label>
            <span>{{ getBudget(detail) }}</span>
          </div>
          <div class="info-item">
            <label>合作方式</label>
            <span>{{ detail.coopMode || '-' }}</span>
          </div>
          <div class="info-item">
            <label>提交人</label>
            <span>{{ getSubmitter(detail) }}</span>
          </div>
          <div class="info-item">
            <label>创建时间</label>
            <span>{{ fmtTime(detail.createdAt) }}</span>
          </div>
        </div>

        <div class="detail-block">
          <h4>需求描述</h4>
          <p class="pre-line">{{ detail.description || '-' }}</p>
        </div>

        <div class="detail-block">
          <h4>标签</h4>
          <div v-if="detail.tags && detail.tags.length" class="tag-list">
            <span v-for="tag in detail.tags" :key="tag" class="tag">{{ tag }}</span>
          </div>
          <p v-else class="pre-line">-</p>
        </div>

        <div class="detail-block">
          <h4>联系方式</h4>
          <div class="info-grid">
            <div class="info-item">
              <label>联系人</label>
              <span>{{ detail.contactName || '-' }}</span>
            </div>
            <div class="info-item">
              <label>职务</label>
              <span>{{ detail.contactTitle || '-' }}</span>
            </div>
            <div class="info-item">
              <label>联系电话</label>
              <span>{{ detail.contactPhone || '-' }}</span>
            </div>
            <div class="info-item">
              <label>邮箱</label>
              <span>{{ detail.contactEmail || '-' }}</span>
            </div>
          </div>
        </div>

        <div class="detail-block">
          <h4>机构简介</h4>
          <p class="pre-line">{{ detail.orgIntro || '-' }}</p>
        </div>

        <div v-if="detail.rejectReason" class="reject-reason">
          驳回原因：{{ detail.rejectReason }}
        </div>
      </template>

      <template #footer>
        <button v-if="detail" class="link-btn" @click="goDetailPage(detailId)">进入详情页 →</button>
        <button class="default-btn" @click="detailVisible = false">关闭</button>
      </template>
    </BaseModal>

    <BaseModal
      :visible="formVisible"
      :title="formMode === 'create' ? '新增需求' : '编辑需求'"
      :badge="formMode === 'edit' && formActions.statusLabel ? formActions.statusLabel : ''"
      size="lg"
      :busy="formSaving"
      :body-class="['form-content', { 'org-admin-form': !isPlatformAdmin }]"
      @close="formVisible = false"
    >
      <p v-if="formLoading" class="modal-tip">加载中…</p>
      <template v-else>
        <template v-if="!isPlatformAdmin">
          <label>所属机构</label>
          <select v-if="organizations.length > 1" v-model="demandForm.orgId">
            <option v-for="item in organizations" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
          <input v-else :value="adminOrgLabel" disabled />
          <label>归属用户</label><input :value="currentUser.displayName || currentUser.userNo || '当前登录账号'" disabled />
        </template>
        <label>需求标题 *</label><input v-model="demandForm.title" />
        <label>需求描述 *</label><textarea v-model="demandForm.description" rows="4"></textarea>
        <div class="form-grid">
          <div><label>所属机构 *</label><select v-model="demandForm.orgId" @change="demandForm.ownerUserId = ''"><option value="">请选择机构</option><option v-for="item in organizations" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
          <div><label>地区</label><input v-model="demandForm.region" /></div>
          <div><label>分类 *</label><select v-model="demandForm.categoryId"><option value="">请选择分类</option><option v-for="item in formCategories" :key="item.id" :value="item.id">{{ item.name }}</option></select></div>
          <div><label>归属用户 *</label><div v-if="ownerUsersTotal > 200 || ownerUserQuery" style="display:flex;gap:6px;margin-bottom:6px"><input v-model="ownerUserQuery" placeholder="搜索归属用户…" @keyup.enter="searchOwnerUsers()" /><button type="button" class="btn-outline" :disabled="ownerUsersSearching" @click="searchOwnerUsers()">{{ ownerUsersSearching ? '搜索中' : '筛选' }}</button></div><select v-model="demandForm.ownerUserId" :disabled="!demandForm.orgId"><option value="">请先选择机构</option><option v-for="item in usersForSelectedOrg" :key="item.userId" :value="item.userId">{{ item.displayName || item.userNo }}</option></select></div>
          <div><label>合作方式（逗号分隔）</label><input v-model="demandForm.coopModeText" placeholder="技术合作，成果转让" /></div>
          <div><label>预算下限（万元）</label><input v-model.number="demandForm.budgetMinWan" type="number" min="0" /></div>
          <div><label>预算上限（万元）</label><input v-model.number="demandForm.budgetMaxWan" type="number" min="0" /></div>
          <div><label>联系人</label><input v-model="demandForm.contactName" /></div>
          <div><label>联系电话</label><input v-model="demandForm.contactPhone" /></div>
        </div>
        <label>标签（逗号分隔）</label><input v-model="demandForm.tagsText" placeholder="AI，智能制造" />
        <label class="checkbox-label"><input v-model="demandForm.budgetNegotiable" type="checkbox" /> 预算可议</label>
        <p v-if="formActions.hint" class="form-action-hint">{{ formActions.hint }}</p>
        <p v-if="formOptionsLoader.status.value === 'loading'" class="muted">正在加载机构与用户选项…</p>
          <div v-else-if="formOptionsLoader.status.value === 'failed'" class="error-text" style="display:flex;align-items:center;gap:8px">
            <span>{{ formOptionsLoader.error.value }}</span>
            <button type="button" class="btn-outline" @click="formOptionsLoader.retry()">重试加载选项</button>
          </div>
          <p v-if="formError" class="error-text">{{ formError }}</p>
      </template>

      <template #footer>
        <button class="default-btn" :disabled="formSaving" @click="formVisible = false">取消</button>
        <button v-if="formActions.canSaveDraft" class="default-btn" :disabled="formLoading || formSaving" @click="saveDemand('draft')">{{ formSaving ? '保存中…' : '保存草稿' }}</button>
        <button v-if="formActions.canSaveContent" class="primary-btn" :disabled="formLoading || formSaving" @click="saveDemand(null)">{{ formSaving ? '保存中…' : '保存修改' }}</button>
        <button v-if="formActions.canPublish" class="primary-btn" :disabled="formLoading || formSaving" @click="saveDemand('publish')">{{ formSaving ? '保存中…' : '直接发布' }}</button>
        <button v-if="formActions.canSubmit" class="primary-btn" :disabled="formLoading || formSaving" @click="saveDemand('submit')">{{ formSaving ? '保存中…' : '提交审核' }}</button>
      </template>
    </BaseModal>

    <BaseModal :visible="auditVisible" title="需求审核" size="sm" :busy="auditSubmitting" @close="closeAudit">
      <div v-if="auditItem" class="audit-target">
        <label>需求标题</label>
        <span :title="auditItem.title">{{ auditItem.title }}</span>
      </div>

      <label class="audit-reason-label">驳回原因</label>
      <textarea
        v-model="auditReason"
        rows="4"
        placeholder="驳回时必填，将反馈给需求提交人"
      ></textarea>

      <p v-if="auditError" class="error-text">{{ auditError }}</p>

      <template #footer>
        <button class="default-btn" :disabled="auditSubmitting" @click="closeAudit">取消</button>
        <button class="reject-btn" :disabled="auditSubmitting" @click="submitReject">
          {{ auditSubmitting ? '提交中…' : '审核驳回' }}
        </button>
        <button class="primary-btn" :disabled="auditSubmitting" @click="submitApprove">
          {{ auditSubmitting ? '提交中…' : '审核通过' }}
        </button>
      </template>
    </BaseModal>

  </div>
</template>

<style scoped>
.requirement-page {
  width: 100%;
}

.filter-card,
.table-card {
  border: 1px solid #e8edf4;
  border-radius: 11px;
  background: #fff;
  box-shadow: 0 2px 14px rgba(40, 72, 110, 0.07);
}

.filter-card {
  padding: 25px 27px;
}

.filters {
  display: grid;
  grid-template-columns: minmax(260px, 1fr) 220px 170px auto;
  align-items: end;
  gap: 16px;
}

.filter-item label {
  display: block;
  margin-bottom: 9px;
  color: #283447;
  font-size: 14px;
  font-weight: 600;
}

.filter-item input,
.filter-item select {
  width: 100%;
  height: 42px;
  padding: 0 13px;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  outline: none;
  background: white;
}

.filter-item input:focus,
.filter-item select:focus {
  border-color: #1677ff;
}

.actions {
  display: flex;
  gap: 12px;
  white-space: nowrap;
}

.primary-btn,
.default-btn {
  height: 42px;
  padding: 0 28px;
  border-radius: 5px;
}

.primary-btn {
  border: 1px solid #1677ff;
  background: #1677ff;
  color: white;
}

.default-btn {
  border: 1px solid #dce4ee;
  background: white;
  color: #4d596a;
}

.table-card {
  margin-top: 14px;
  overflow-x: auto;
}

table {
  width: 100%;
  min-width: 1400px;
  border-collapse: collapse;
  table-layout: fixed;
}

th,
td {
  height: 64px;
  padding: 0 14px;
  border-bottom: 1px solid #edf1f5;
  color: #4d596a;
  font-size: 13px;
  text-align: left;
}

th {
  color: #273346;
  font-weight: 600;
}

th:nth-child(1) {
  width: 130px;
}

th:nth-child(2) {
  width: 220px;
}

th:nth-child(3) {
  width: 110px;
}

th:nth-child(4) {
  width: 150px;
}

th:nth-child(5) {
  width: 100px;
}

th:nth-child(6) {
  width: 120px;
}

th:nth-child(7) {
  width: 95px;
}

th:nth-child(8) {
  width: 90px;
}

th:nth-child(9) {
  width: 140px;
}

th:nth-child(10) {
  width: 110px;
}

tbody tr:hover {
  background: #fafcff;
}

.title-cell,
.ellipsis-cell {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: 4px;
}

.status i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.status.pending {
  background: #edf4ff;
  color: #317dea;
}

.status.pending i {
  background: #317dea;
}

.status.published {
  color: #22b779;
}

.status.published i {
  background: #22b779;
}

.status.matched {
  background: #f0edff;
  color: #7a64f6;
}

.status.matched i {
  background: #7a64f6;
}

.status.draft,
.status.closed {
  background: #f0f2f5;
  color: #8994a3;
}

.status.draft i,
.status.closed i {
  background: #8994a3;
}

.status.cancelled {
  background: #fff1e4;
  color: #ff8c25;
}

.status.cancelled i {
  background: #ff8c25;
}

.status.rejected {
  background: #fff0f2;
  color: #ed5663;
}

.status.rejected i {
  background: #ed5663;
}

.operation {
  display: flex;
  gap: 7px;
  white-space: nowrap;
}

.operation button {
  padding: 0;
  border: 0;
  background: transparent;
  color: #1677ff;
}

.operation span {
  color: #d4dbe5;
}

.empty {
  height: 180px;
  text-align: center;
  color: #99a4b2;
}

.error-cell {
  height: 140px;
  text-align: center;
  color: #ed5663;
}

.retry-btn {
  margin-left: 12px;
  padding: 6px 18px;
  border: 1px solid #ed5663;
  border-radius: 5px;
  background: white;
  color: #ed5663;
  cursor: pointer;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 74px;
  padding: 12px;
}

.pagination select {
  height: 38px;
  margin-left: 15px;
  padding: 0 12px;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  background: white;
}

.pagination button {
  min-width: 38px;
  height: 38px;
  border: 1px solid #dfe5ed;
  border-radius: 5px;
  background: white;
}

.pagination button.active {
  border-color: #1677ff;
  background: #1677ff;
  color: white;
}

.pagination button:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.form-action-hint {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 12px;
  line-height: 1.6;
}

:deep(.link-btn) {
  min-width: auto;
  margin-right: auto;
  border: 0;
  background: transparent;
  color: #1677ff;
  font-weight: 600;
}

.modal-tip {
  padding: 40px 0;
  color: #99a4b2;
  text-align: center;
}

.modal-error {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 40px 0;
  color: #ed5663;
}

.modal-error button {
  padding: 6px 18px;
  border: 1px solid #ed5663;
  border-radius: 5px;
  background: white;
  color: #ed5663;
  cursor: pointer;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.detail-head h4 {
  margin: 0;
  color: #1b2738;
  font-size: 17px;
  line-height: 1.5;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px 24px;
  margin-bottom: 16px;
  padding: 14px 16px;
  border: 1px solid #edf1f5;
  border-radius: 8px;
  background: #fafcff;
}

.info-item label {
  display: block;
  margin-bottom: 4px;
  color: #7d8897;
  font-size: 12px;
}

.info-item span {
  color: #344154;
  font-size: 13px;
  word-break: break-all;
}

.detail-block {
  margin-bottom: 16px;
}

.detail-block h4 {
  margin: 0 0 8px;
  color: #314054;
  font-size: 14px;
}

.detail-block p {
  margin: 0;
  color: #515e70;
  font-size: 13px;
  line-height: 1.8;
}

.pre-line {
  white-space: pre-line;
}

.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tag {
  padding: 3px 10px;
  border-radius: 3px;
  background: #edf4ff;
  color: #2f7de1;
  font-size: 12px;
}

.reject-reason {
  padding: 10px 14px;
  border-radius: 6px;
  background: #fff0f2;
  color: #ed5663;
  font-size: 13px;
  line-height: 1.7;
}

.audit-target {
  margin-bottom: 14px;
}

.audit-target label {
  display: block;
  margin-bottom: 5px;
  color: #7d8897;
  font-size: 12px;
}

.audit-target span {
  color: #1b2738;
  font-size: 14px;
  font-weight: 600;
}

.audit-reason-label {
  display: block;
  margin-bottom: 8px;
  color: #283447;
  font-size: 14px;
  font-weight: 600;
}

.audit-modal textarea {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  outline: none;
  resize: vertical;
  font-size: 13px;
  font-family: inherit;
}

.audit-modal textarea:focus {
  border-color: #1677ff;
}

.error-text {
  margin: 10px 0 0;
  color: #ed5663;
  font-size: 13px;
}

:deep(.form-content label) {
  display: block;
  margin: 0 0 6px;
}

:deep(.form-content input:not([type='checkbox'])),
:deep(.form-content select),
:deep(.form-content textarea) {
  margin: 0 0 14px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.checkbox-label {
  display: flex !important;
  align-items: center;
  gap: 7px;
}

.checkbox-label input {
  width: auto;
  margin: 0;
}

.org-admin-form .form-grid > div:nth-child(1),
.org-admin-form .form-grid > div:nth-child(4) {
  display: none;
}
</style>
