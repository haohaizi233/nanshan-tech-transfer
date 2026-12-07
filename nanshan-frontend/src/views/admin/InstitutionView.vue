<script setup>
import {
  computed,
  reactive,
  ref
} from 'vue'

import { api } from '../../api/client'
import { invalidateQueryTags } from '../../api/adminQueryCache'
import { useAbortable } from '../../api/useAbortable'
import { useAdminPageLifecycle } from '../../composables/useAdminPageLifecycle.js'
import { dispatchAdminNotificationRefresh } from '../../utils/adminEvents.js'
import { alertDialog, confirmDialog } from '../../utils/appDialog.js'

defineOptions({ name: 'InstitutionView' })
import { validateContactWay } from '../../utils/contactValidation.js'
import { reconcileAdminRow, removeAdminRow } from '../../utils/adminRowRefresh.js'

const KIND_OPTIONS = [
  { value: 'platform', label: '平台' },
  { value: 'invest', label: '投资机构' },
  { value: 'service', label: '服务机构' },
  { value: 'university', label: '高校' },
  { value: 'institute', label: '科研院所' },
  { value: 'enterprise', label: '企业' },
  { value: 'other', label: '其他机构' }
]

const STATUS_OPTIONS = [
  { value: 'active', label: '已上架' },
  { value: 'disabled', label: '已下架' }
]

const PLATFORM_TYPE_OPTIONS = [
  { value: 'poc', label: '概念验证中心' },
  { value: 'pilot', label: '中小试基地' },
  { value: 'other', label: '其他' }
]

const platformTypeLabel = key => ({
  poc: '概念验证中心',
  pilot: '中小试基地',
  other: '其他'
}[key] || '其他')

const kindLabel = item => {
  if (item.kind === 'platform') {
    return item.platformType || platformTypeLabel(item.platformTypeKey)
  }
  return {
    invest: '投资机构',
    service: '服务机构',
    university: '高校',
    institute: '科研院所',
    enterprise: '企业',
    other: '其他机构'
  }[item.kind] || '未分类'
}

const kindClass = item => ({
  platform: 'tag-platform',
  invest: 'tag-invest',
  service: 'tag-service',
  university: 'tag-university',
  institute: 'tag-institute',
  enterprise: 'tag-enterprise',
  other: 'tag-other'
}[item.kind] || 'tag-none')

const fmtTime = v => (v ? String(v).replace('T', ' ').slice(0, 16) : '-')

const platformSummary = item => {
  if (!item) return '-'
  return item.intro || item.functionText || '-'
}

const filters = reactive({
  keyword: '',
  kind: '',
  status: ''
})

const applied = reactive({
  keyword: '',
  kind: '',
  status: ''
})

const currentPage = ref(1)
const pageSize = ref(10)

const rows = ref([])
const total = ref(0)
const totalPages = ref(1)
const loading = ref(false)
const loadError = ref('')
const actionError = ref('')

const registrationVisible = ref(false)
const registrationLoading = ref(false)
const registrationError = ref('')
const registrationRows = ref([])
const registrationStatus = ref('pending')
const reviewingRegistrationId = ref(null)
const rejectTarget = ref(null)
const rejectReason = ref('')

const modalVisible = ref(false)
const modalMode = ref('view')
const modalLoading = ref(false)
const modalError = ref('')
const saving = ref(false)
const currentItem = ref(null)

const form = reactive({
  kind: 'platform',
  name: '',
  region: '',
  intro: '',
  label: '',
  sortOrder: 0,
  contact: '',
  phone: '',
  unit: '',
  platformTypeKey: 'poc',
  functionText: '',
  serialNo: null
})

const pages = computed(() => {
  const count = totalPages.value

  if (count <= 7) {
    return Array.from({ length: count }, (_, index) => index + 1)
  }

  if (currentPage.value <= 4) {
    return [1, 2, 3, 4, 5, '...', count]
  }

  if (currentPage.value >= count - 3) {
    return [1, '...', count - 4, count - 3, count - 2, count - 1, count]
  }

  return [1, '...', currentPage.value - 1, currentPage.value, currentPage.value + 1, '...', count]
})

const abortable = useAbortable()
const listChannel = abortable.createChannel('list')
const detailChannel = abortable.createChannel('detail')
const regChannel = abortable.createChannel('registrations')

async function loadList({ background = false } = {}) {
  const guard = lifecycle.beginRequest('list')
  if (!background) {
    loading.value = true
    loadError.value = ''
  }
  try {
    const res = await listChannel.runDetailed('/admin/institutions', {
      params: {
        page: currentPage.value,
        pageSize: pageSize.value,
        keyword: applied.keyword.trim(),
        kind: applied.kind,
        status: applied.status
      }
    })
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      if (!background) {
        rows.value = []
        total.value = 0
        totalPages.value = 1
        loadError.value = res.error?.message || '加载失败'
      }
      return
    }
    const data = res.data || {}
    rows.value = data.list || []
    total.value = data.total || 0
    totalPages.value = data.totalPages || Math.max(1, Math.ceil(total.value / pageSize.value))
    lifecycle.markLoaded()
  } finally {
    if (!background && lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      loading.value = false
    }
  }
}

const applyInstitutionRow = (updated, { created = false } = {}) => {
  const result = reconcileAdminRow(rows.value, updated, {
    filters: applied,
    keywordFields: ['name', 'intro', 'label', 'unit'],
    exactFields: ['kind', 'status'],
    page: currentPage.value,
    pageSize: pageSize.value,
    created,
  })
  rows.value = result.rows
  total.value = Math.max(0, total.value + result.totalDelta)
  totalPages.value = Math.max(1, Math.ceil(total.value / pageSize.value))
  if (currentPage.value > totalPages.value) currentPage.value = totalPages.value
  return currentPage.value > 1 && rows.value.length === 0 && total.value > 0
}

const refreshInstitutionRow = async (id, options = {}) => {
  invalidateQueryTags(['institutions', 'organizations', 'dashboard'])
  dispatchAdminNotificationRefresh('institution-mutation')
  try {
    const updated = options.updated?.id
      ? options.updated
      : { ...await api(`/admin/institutions/${id}`), ...(options.updated || {}) }
    if (applyInstitutionRow(updated, options)) await loadList()
  } catch (err) {
    if (err.status === 404) {
      const existed = rows.value.some(row => String(row.id) === String(id))
      rows.value = removeAdminRow(rows.value, id)
      if (existed) total.value = Math.max(0, total.value - 1)
      totalPages.value = Math.max(1, Math.ceil(total.value / pageSize.value))
      if (currentPage.value > totalPages.value) currentPage.value = totalPages.value
      if (currentPage.value > 1 && rows.value.length === 0 && total.value > 0) await loadList()
      return
    }
    actionError.value = `记录已保存，但列表行刷新失败：${err.message || '请稍后重试'}`
  }
}

const applyRegistrationRow = (item, status, rejectReason = '') => {
  if (registrationStatus.value === 'pending') {
    registrationRows.value = removeAdminRow(registrationRows.value, item.id)
  } else {
    registrationRows.value = registrationRows.value.map(row => String(row.id) === String(item.id)
      ? { ...row, registrationStatus: status, rejectReason }
      : row)
  }
}

const lifecycle = useAdminPageLifecycle({
  name: 'InstitutionView',
  staleMs: 30_000,
  invalidateTags: ['institutions'],
  onLoad: () => loadList(),
  onRevalidate: () => loadList({ background: true }),
  onDeactivateCleanup: ({ securityReset } = {}) => {
    modalVisible.value = false
    registrationVisible.value = false
    rejectTarget.value = null
    rejectReason.value = ''
    currentItem.value = null
    modalError.value = ''
    actionError.value = ''
    listChannel.abort()
    detailChannel.abort()
    regChannel.abort()
    if (securityReset) {
      rows.value = []
      total.value = 0
      totalPages.value = 1
      loadError.value = ''
      registrationRows.value = []
    }
  },
})

const handleSearch = () => {
  Object.assign(applied, filters)
  currentPage.value = 1
  loadList()
}

const reset = () => {
  Object.assign(filters, { keyword: '', kind: '', status: '' })
  Object.assign(applied, { keyword: '', kind: '', status: '' })
  currentPage.value = 1
  loadList()
}

const changePage = page => {
  if (page === '...') return
  if (page < 1 || page > totalPages.value) return
  currentPage.value = page
  loadList()
}

const handlePageSizeChange = () => {
  currentPage.value = 1
  loadList()
}

const loadRegistrations = async () => {
  const guard = lifecycle.beginRequest('registrations')
  registrationLoading.value = true
  registrationError.value = ''
  try {
    const res = await regChannel.runDetailed('/admin/institution-registrations', {
      params: { page: 1, pageSize: 50, registrationStatus: registrationStatus.value }
    })
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      registrationRows.value = []
      registrationError.value = res.error?.message || '加载注册申请失败'
      return
    }
    registrationRows.value = res.data?.list || []
  } finally {
    if (lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      registrationLoading.value = false
    }
  }
}

const openRegistrationReview = () => {
  registrationVisible.value = true
  rejectTarget.value = null
  rejectReason.value = ''
  loadRegistrations()
}

const approveRegistration = async item => {
  const ok = await confirmDialog({
    title: '通过注册申请',
    message: `确认通过“${item.name}”的机构注册申请吗？`,
    confirmText: '确认通过',
    tone: 'primary',
  })
  if (!ok) return
  reviewingRegistrationId.value = item.id
  registrationError.value = ''
  try {
    const result = await api(`/admin/institution-registrations/${item.id}/approve`, { method: 'POST' })
    applyRegistrationRow(item, 'approved')
    if (result.orgId) await refreshInstitutionRow(result.orgId, { created: true })
  } catch (err) {
    registrationError.value = err.message || '审核通过失败'
  } finally {
    reviewingRegistrationId.value = null
  }
}

const openRejectRegistration = item => {
  rejectTarget.value = item
  rejectReason.value = ''
  registrationError.value = ''
}

const rejectRegistration = async () => {
  if (!rejectReason.value.trim()) {
    registrationError.value = '请填写驳回原因'
    return
  }
  reviewingRegistrationId.value = rejectTarget.value.id
  registrationError.value = ''
  try {
    const rejected = rejectTarget.value
    await api(`/admin/institution-registrations/${rejected.id}/reject`, {
      method: 'POST', body: { reason: rejectReason.value.trim() }
    })
    applyRegistrationRow(rejected, 'rejected', rejectReason.value.trim())
    rejectTarget.value = null
  } catch (err) {
    registrationError.value = err.message || '驳回申请失败'
  } finally {
    reviewingRegistrationId.value = null
  }
}

const openView = async item => {
  const guard = lifecycle.beginRequest('detail')
  modalMode.value = 'view'
  modalVisible.value = true
  modalLoading.value = true
  modalError.value = ''
  try {
    const res = await detailChannel.runDetailed(`/admin/institutions/${item.id}`)
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      currentItem.value = null
      modalError.value = res.error?.message || '加载失败'
      return
    }
    currentItem.value = res.data
  } finally {
    if (lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      modalLoading.value = false
    }
  }
}

const fillForm = item => {
  Object.assign(form, {
    kind: item.kind || 'platform',
    name: item.name || '',
    region: item.region || '',
    intro: item.intro || '',
    label: item.label || '',
    sortOrder: item.sortOrder || 0,
    contact: item.contact || '',
    phone: item.phone || '',
    unit: item.unit || '',
    platformTypeKey: item.platformTypeKey || 'poc',
    functionText: item.functionText || '',
    serialNo: item.serialNo || null
  })
}

const openEdit = item => {
  modalMode.value = 'edit'
  currentItem.value = item
  modalError.value = ''
  fillForm(item)
  modalVisible.value = true
}

const openCreate = () => {
  modalMode.value = 'create'
  currentItem.value = null
  modalError.value = ''
  Object.assign(form, {
    kind: 'platform',
    name: '',
    region: '',
    intro: '',
    label: '',
    sortOrder: 0,
    contact: '',
    phone: '',
    unit: '',
    platformTypeKey: 'poc',
    functionText: '',
    serialNo: null
  })
  modalVisible.value = true
}

const closeModal = () => {
  modalVisible.value = false
}

const save = async () => {
  if (!form.name.trim()) {
    modalError.value = '请输入机构名称'
    return
  }
  const phoneCheck = validateContactWay(form.phone, { required: false, label: '联系方式' })
  if (!phoneCheck.ok) {
    modalError.value = phoneCheck.message
    return
  }

  saving.value = true
  modalError.value = ''
  try {
    const body = {
      name: form.name.trim(),
      region: form.region.trim(),
      intro: form.intro.trim(),
      label: form.label.trim(),
      sortOrder: Number(form.sortOrder) || 0
    }
    if (form.kind === 'platform') {
      const typeOpt = PLATFORM_TYPE_OPTIONS.find(item => item.value === form.platformTypeKey)
      body.contact = form.contact.trim()
      body.phone = phoneCheck.value
      body.unit = form.unit.trim()
      body.functionText = form.functionText.trim()
      body.platformTypeKey = form.platformTypeKey
      body.platformType = typeOpt ? typeOpt.label : form.platformTypeKey
      if (form.serialNo != null && form.serialNo !== '') {
        body.serialNo = Number(form.serialNo) || 0
      }
    }

    const created = modalMode.value === 'create'
    let saved
    if (created) {
      body.kind = form.kind
      saved = await api('/admin/institutions', { method: 'POST', body })
    } else {
      await api(`/admin/institutions/${currentItem.value.id}`, { method: 'PATCH', body })
      saved = { id: currentItem.value.id }
    }

    closeModal()
    await refreshInstitutionRow(saved.id, { created })
  } catch (err) {
    modalError.value = err.message || '保存失败'
  } finally {
    saving.value = false
  }
}

const toggleStatus = async item => {
  const goingOnline = item.status !== 'active'
  const action = goingOnline ? '上架' : '下架'

  const ok = await confirmDialog({
    title: `${action}机构`,
    message: `确定${action}机构《${item.name}》吗？`,
    confirmText: `确定${action}`,
    tone: goingOnline ? 'primary' : 'danger',
  })
  if (!ok) return

  actionError.value = ''
  try {
    const updated = await api(`/admin/institutions/${item.id}/${goingOnline ? 'online' : 'offline'}`, { method: 'POST' })
    await refreshInstitutionRow(item.id, { updated })
  } catch (err) {
    actionError.value = err.message || '操作失败'
  }
}

const exporting = ref(false)

const escapeCsv = value => `"${String(value ?? '').replaceAll('"', '""')}"`

const exportData = async () => {
  exporting.value = true
  actionError.value = ''
  try {
    const all = []
    let total = 0
    for (let page = 1; page <= 20; page++) {
      const data = await api('/admin/institutions', {
        params: {
          page,
          pageSize: 50,
          keyword: applied.keyword.trim(),
          kind: applied.kind,
          status: applied.status
        }
      })
      total = Number(data?.total || 0)
      all.push(...(data.list || []))
      if (page >= (data.totalPages || 1)) break
    }

    if (total > all.length) {
      await alertDialog({
        title: '导出提示',
        message: '导出数据超过1000条上限，仅导出前1000条。如需完整数据请缩小筛选范围或联系管理员。',
      })
    }

    const csv = [
      ['ID', '序号', '机构名称', '机构类型', '所在地区', '依托单位', '平台功能', '联系人', '联系方式', '标签', '简介', '状态', '更新时间'],
      ...all.map(item => [
        item.id,
        item.serialNo || '',
        item.name,
        kindLabel(item),
        item.region,
        item.unit,
        item.functionText,
        item.contact,
        item.phone,
        item.label,
        item.intro,
        item.status === 'active' ? '已上架' : '已下架',
        fmtTime(item.updatedAt)
      ])
    ].map(row => row.map(escapeCsv).join(',')).join('\n')

    const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = '机构列表.csv'
    link.click()
    URL.revokeObjectURL(url)
  } catch (err) {
    actionError.value = err.message || '导出失败'
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <div class="institution-page">
    <section class="filter-card">
      <div class="filter-row">
        <div class="filter-item keyword">
          <label>关键词</label>
          <input
            v-model="filters.keyword"
            placeholder="请输入机构名称、标签或简介关键词"
            @keyup.enter="handleSearch"
          />
        </div>

        <div class="filter-item">
          <label>机构类型</label>
          <select v-model="filters.kind" @change="handleSearch">
            <option value="">
              请选择机构类型
            </option>
            <option
              v-for="item in KIND_OPTIONS"
              :key="item.value"
              :value="item.value"
            >
              {{ item.label }}
            </option>
          </select>
        </div>

        <div class="filter-item">
          <label>状态</label>
          <select v-model="filters.status" @change="handleSearch">
            <option value="">
              请选择状态
            </option>
            <option
              v-for="item in STATUS_OPTIONS"
              :key="item.value"
              :value="item.value"
            >
              {{ item.label }}
            </option>
          </select>
        </div>

        <div class="filter-actions">
          <button
            type="button"
            class="primary-btn"
            @click="handleSearch"
          >
            查询
          </button>

          <button
            type="button"
            class="default-btn"
            @click="reset"
          >
            重置
          </button>

          <button
            type="button"
            class="outline-btn"
            @click="openRegistrationReview"
          >
            注册申请审核
          </button>

          <button
            type="button"
            class="primary-btn"
            @click="openCreate"
          >
            ＋ 新增机构
          </button>
        </div>
      </div>
    </section>

    <section class="table-card">
      <div class="table-wrapper">
        <SmartTable>
        <table>
          <thead>
            <tr>
              <th class="col-id">ID</th>
              <th class="col-name">机构名称</th>
              <th class="col-kind">机构类型</th>
              <th class="col-region">所在地区</th>
              <th class="col-unit">依托单位</th>
              <th class="col-label">标签</th>
              <th class="col-intro">简介</th>
              <th class="col-status">状态</th>
              <th class="col-time">更新时间</th>
              <th class="col-ops">操作</th>
            </tr>
          </thead>

          <tbody>
            <tr
              v-for="item in rows"
              :key="item.id"
            >
              <td class="col-id">{{ item.id }}</td>

              <td
                class="name-cell col-name"
                :title="item.name"
              >
                {{ item.name || '-' }}
              </td>

              <td class="col-kind">
                <span
                  class="type-tag"
                  :class="kindClass(item)"
                >
                  {{ kindLabel(item) }}
                </span>
              </td>

              <td
                class="label-cell col-region"
                :title="item.region"
              >
                {{ item.region || '-' }}
              </td>

              <td
                class="label-cell col-unit"
                :title="item.unit"
              >
                {{ item.unit || '-' }}
              </td>

              <td
                class="label-cell col-label"
                :title="item.label"
              >
                {{ item.label || '-' }}
              </td>

              <td
                class="intro-cell col-intro"
                :title="platformSummary(item)"
              >
                {{ platformSummary(item) }}
              </td>

              <td class="col-status">
                <span
                  class="status"
                  :class="{
                    online: item.status === 'active',
                    offline: item.status !== 'active'
                  }"
                >
                  <i></i>

                  {{ item.status === 'active' ? '已上架' : '已下架' }}
                </span>
              </td>

              <td class="time-cell col-time">
                {{ fmtTime(item.updatedAt) }}
              </td>

              <td class="col-ops">
                <div class="operation">
                  <button type="button" @click="openView(item)">
                    查看
                  </button>

                  <span>|</span>

                  <button type="button" @click="openEdit(item)">
                    编辑
                  </button>

                  <span>|</span>

                  <button type="button" @click="toggleStatus(item)">
                    {{ item.status === 'active' ? '下架' : '上架' }}
                  </button>
                </div>
              </td>
            </tr>

            <tr v-if="loading">
              <td
                colspan="10"
                class="state-row"
              >
                加载中…
              </td>
            </tr>

            <tr v-else-if="loadError">
              <td
                colspan="10"
                class="state-row error"
              >
                {{ loadError }}

                <button
                  type="button"
                  class="retry-btn"
                  @click="loadList"
                >
                  重试
                </button>
              </td>
            </tr>

            <tr v-else-if="rows.length === 0">
              <td
                colspan="10"
                class="state-row"
              >
                暂无符合条件的机构
              </td>
            </tr>
          </tbody>
        </table>
        </SmartTable>
      </div>

      <div
        v-if="actionError"
        class="action-error"
      >
        {{ actionError }}
      </div>

      <div class="batch-right">
        <button
          type="button"
          class="outline-btn"
          :disabled="exporting"
          @click="exportData"
        >
          {{ exporting ? '导出中…' : '⇩ 导出数据' }}
        </button>
      </div>

      <div class="pagination">
        <span>
          共 {{ total }} 条
        </span>

        <select
          v-model="pageSize"
          @change="handlePageSizeChange"
        >
          <option :value="10">
            10条/页
          </option>
          <option :value="20">
            20条/页
          </option>
          <option :value="50">
            50条/页
          </option>
        </select>

        <button
          type="button"
          :disabled="currentPage === 1"
          @click="changePage(currentPage - 1)"
        >
          ‹
        </button>

        <template
          v-for="(page, index) in pages"
          :key="`${page}-${index}`"
        >
          <span
            v-if="page === '...'"
            class="ellipsis"
          >
            ...
          </span>

          <button
            v-else
            type="button"
            :class="{ active: currentPage === page }"
            @click="changePage(page)"
          >
            {{ page }}
          </button>
        </template>

        <button
          type="button"
          :disabled="currentPage === totalPages"
          @click="changePage(currentPage + 1)"
        >
          ›
        </button>
      </div>
    </section>

    <BaseModal
      :visible="registrationVisible"
      title="机构注册申请审核"
      width="min(1180px, calc(100vw - 40px))"
      :busy="Boolean(reviewingRegistrationId)"
      @close="registrationVisible = false"
    >
      <div class="registration-toolbar">
          <label>申请状态
            <select v-model="registrationStatus" @change="loadRegistrations">
              <option value="pending">待审核</option>
              <option value="approved">已通过</option>
              <option value="rejected">已驳回</option>
              <option value="all">全部</option>
            </select>
          </label>
          <button type="button" class="default-btn" :disabled="registrationLoading" @click="loadRegistrations">刷新</button>
        </div>
        <p v-if="registrationError" class="modal-error">{{ registrationError }}</p>
        <div class="registration-table-wrap">
          <SmartTable>
          <table class="registration-table">
            <thead><tr><th>机构</th><th>类型 / 地区</th><th>申请人</th><th>账号</th><th>申请时间</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-if="registrationLoading"><td colspan="7" class="state-row">加载中…</td></tr>
              <tr v-else-if="!registrationRows.length"><td colspan="7" class="state-row">暂无注册申请</td></tr>
              <tr v-for="item in registrationRows" :key="item.id">
                <td><strong>{{ item.name }}</strong><small v-if="item.creditCode">信用代码：{{ item.creditCode }}</small></td>
                <td>{{ kindLabel(item) }}<small>{{ item.region || '-' }}</small></td>
                <td>{{ item.applicantName || '-' }}<small>{{ item.applicantPhone || '-' }}</small></td>
                <td>{{ item.username || '-' }}</td>
                <td>{{ fmtTime(item.appliedAt) }}</td>
                <td><span class="registration-status" :class="item.registrationStatus">{{ { pending: '待审核', approved: '已通过', rejected: '已驳回' }[item.registrationStatus] || item.registrationStatus }}</span><small v-if="item.rejectReason">{{ item.rejectReason }}</small></td>
                <td>
                  <div v-if="item.registrationStatus === 'pending'" class="review-actions">
                    <button type="button" class="approve-btn" :disabled="Boolean(reviewingRegistrationId)" @click="approveRegistration(item)">通过</button>
                    <button type="button" class="reject-btn" :disabled="Boolean(reviewingRegistrationId)" @click="openRejectRegistration(item)">驳回</button>
                  </div>
                  <span v-else>-</span>
                </td>
              </tr>
            </tbody>
          </table>
          </SmartTable>
        </div>
      <div v-if="rejectTarget" class="reject-panel">
        <strong>驳回“{{ rejectTarget.name }}”</strong>
        <textarea v-model="rejectReason" rows="3" maxlength="500" placeholder="请填写驳回原因（必填）"></textarea>
        <div><button type="button" class="default-btn" :disabled="Boolean(reviewingRegistrationId)" @click="rejectTarget = null">取消</button><button type="button" class="reject-btn" :disabled="Boolean(reviewingRegistrationId)" @click="rejectRegistration">确认驳回</button></div>
      </div>
    </BaseModal>

    <BaseModal
      :visible="modalVisible"
      :title="modalMode === 'view' ? '机构详情' : modalMode === 'create' ? '新增机构' : '编辑机构'"
      size="lg"
      :busy="saving"
      @close="closeModal"
    >

        <div
          v-if="modalMode === 'view'"
          class="detail-grid"
        >
          <template v-if="modalLoading">
            <div class="full state-text">
              加载中…
            </div>
          </template>

          <template v-else-if="modalError">
            <div class="full state-text error">
              {{ modalError }}
            </div>
          </template>

          <template v-else-if="currentItem">
            <div>
              <label>机构编号</label>
              <strong>{{ currentItem.id }}</strong>
            </div>

            <div>
              <label>机构名称</label>
              <strong>{{ currentItem.name || '-' }}</strong>
            </div>

            <div>
              <label>机构类型</label>
              <strong>{{ kindLabel(currentItem) }}</strong>
            </div>

            <div>
              <label>所在地区</label>
              <strong>{{ currentItem.region || '-' }}</strong>
            </div>

            <div>
              <label>状态</label>
              <strong>{{ currentItem.status === 'active' ? '已上架' : '已下架' }}</strong>
            </div>

            <div>
              <label>标签</label>
              <strong>{{ currentItem.label || '-' }}</strong>
            </div>

            <div>
              <label>排序</label>
              <strong>{{ currentItem.sortOrder }}</strong>
            </div>

            <template v-if="currentItem.kind === 'platform'">
              <div>
                <label>序号</label>
                <strong>{{ currentItem.serialNo || '-' }}</strong>
              </div>

              <div>
                <label>依托单位</label>
                <strong>{{ currentItem.unit || '-' }}</strong>
              </div>

              <div>
                <label>平台类型</label>
                <strong>{{ currentItem.platformType || platformTypeLabel(currentItem.platformTypeKey) }}</strong>
              </div>

              <div>
                <label>联系人</label>
                <strong>{{ currentItem.contact || '-' }}</strong>
              </div>

              <div>
                <label>联系方式</label>
                <strong>{{ currentItem.phone || '-' }}</strong>
              </div>

              <div class="full">
                <label>平台功能</label>
                <strong>{{ currentItem.functionText || '-' }}</strong>
              </div>
            </template>

            <div class="full">
              <label>简介</label>
              <strong>{{ currentItem.intro || '-' }}</strong>
            </div>

            <div
              v-if="currentItem.detailInfo"
              class="full"
            >
              <label>详细信息</label>
              <strong>{{ currentItem.detailInfo }}</strong>
            </div>

            <div class="full">
              <label>更新时间</label>
              <strong>{{ fmtTime(currentItem.updatedAt) }}</strong>
            </div>
          </template>
        </div>

        <div
          v-else
          class="form-grid"
        >
          <label>
            机构名称 *

            <input
              v-model="form.name"
              placeholder="请输入机构名称"
            />
          </label>

          <label v-if="modalMode === 'create'">
            机构类型 *

            <select v-model="form.kind">
              <option
                v-for="item in KIND_OPTIONS"
                :key="item.value"
                :value="item.value"
              >
                {{ item.label }}
              </option>
            </select>
          </label>

          <label>
            所在地区

            <input
              v-model="form.region"
              placeholder="如：广东·深圳南山"
            />
          </label>

          <label>
            标签

            <input
              v-model="form.label"
              placeholder="如：概念验证、投融资"
            />
          </label>

          <label>
            排序

            <input
              v-model.number="form.sortOrder"
              type="number"
            />
          </label>

          <template v-if="form.kind === 'platform'">
            <label>
              平台类型

              <select v-model="form.platformTypeKey">
                <option
                  v-for="item in PLATFORM_TYPE_OPTIONS"
                  :key="item.value"
                  :value="item.value"
                >
                  {{ item.label }}
                </option>
              </select>
            </label>

            <label>
              序号

              <input
                v-model.number="form.serialNo"
                type="number"
                min="0"
              />
            </label>

            <label>
              依托单位

              <input v-model="form.unit" />
            </label>

            <label>
              联系人

              <input v-model="form.contact" />
            </label>

            <label>
              联系方式

              <input v-model="form.phone" />
            </label>

            <label class="full">
              平台功能

              <textarea
                v-model="form.functionText"
                rows="4"
              ></textarea>
            </label>
          </template>

          <label class="full">
            简介

            <textarea
              v-model="form.intro"
              rows="4"
            ></textarea>
          </label>
        </div>

        <div
          v-if="modalError && modalMode !== 'view'"
          class="modal-error"
        >
          {{ modalError }}
        </div>

      <template #footer>
        <button
          type="button"
          class="default-btn"
          :disabled="saving"
          @click="closeModal"
        >
          {{ modalMode === 'view' ? '关闭' : '取消' }}
        </button>

        <button
          v-if="modalMode !== 'view'"
          type="button"
          class="primary-btn"
          :disabled="saving"
          @click="save"
        >
          {{ saving ? '保存中…' : '保存' }}
        </button>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.institution-page {
  width: 100%;
}

.filter-card,
.table-card {
  border: 1px solid #e8edf4;
  border-radius: 11px;
  background: #fff;
  box-shadow:
    0 2px 14px rgba(40, 72, 110, 0.07);
}

.filter-card {
  padding: 26px 28px;
}

.filter-row {
  display: grid;
  grid-template-columns:
    1.35fr 1fr 1fr auto;
  align-items: end;
  gap: 28px;
}

.filter-item label {
  display: block;
  margin-bottom: 9px;
  color: #283447;
  font-size: 14px;
  font-weight: 600;
}

.filter-item input,
.filter-item select,
.pagination select,
.form-grid input,
.form-grid select,
.form-grid textarea {
  width: 100%;
  height: 42px;
  padding: 0 13px;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  outline: none;
  background: white;
}

.form-grid textarea {
  height: auto;
  padding-top: 10px;
  resize: vertical;
}

.filter-item input:focus,
.filter-item select:focus,
.form-grid input:focus,
.form-grid select:focus,
.form-grid textarea:focus {
  border-color: #1677ff;
}

.filter-actions {
  display: flex;
  gap: 12px;
}

.primary-btn,
.default-btn,
.outline-btn {
  height: 42px;
  padding: 0 24px;
  border-radius: 5px;
}

.primary-btn {
  border: 1px solid #1677ff;
  background: #1677ff;
  color: white;
}

.primary-btn:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.default-btn {
  border: 1px solid #dce4ee;
  background: white;
  color: #4f5c6d;
}

.outline-btn {
  border: 1px solid #78afff;
  background: white;
  color: #1677ff;
}

.outline-btn:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.table-card {
  margin-top: 14px;
}

.registration-toolbar {
  display: flex;
  align-items: end;
  gap: 12px;
  padding-bottom: 16px;
  margin-bottom: 16px;
  border-bottom: 1px solid #e2ecfc;
}

.registration-toolbar label {
  color: #344154;
  font-size: 13px;
  font-weight: 600;
}

.registration-toolbar select {
  height: 34px;
  margin-left: 8px;
  padding: 0 8px;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  background: #fff;
}

.registration-toolbar .default-btn,
.review-actions button,
.reject-panel button {
  height: 34px;
  padding: 0 13px;
}

.registration-table-wrap {
  max-height: min(60vh, 520px);
  overflow: auto;
}

.registration-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: auto;
}

.registration-table th,
.registration-table td {
  height: auto;
  padding: 12px 14px;
  border-bottom: 1px solid #edf1f5;
  color: #4f5b6d;
  font-size: 13px;
  text-align: left;
  vertical-align: top;
  word-break: break-word;
}

.registration-table th {
  color: #29364a;
  font-weight: 600;
  white-space: nowrap;
}

.registration-table th:nth-child(5),
.registration-table td:nth-child(5) {
  white-space: nowrap;
}

.registration-table small {
  display: block;
  margin-top: 4px;
  color: #8b97a8;
}

.registration-status {
  display: inline-block;
  padding: 4px 7px;
  border-radius: 4px;
  font-size: 12px;
}

.registration-status.pending { color: #b7791f; background: #fff7e5; }
.registration-status.approved { color: #168452; background: #eaf8f0; }
.registration-status.rejected { color: #d14343; background: #fff0f0; }

.review-actions,
.reject-panel > div {
  display: flex;
  gap: 8px;
}

.approve-btn,
.reject-btn {
  border: 0;
  border-radius: 5px;
  color: #fff;
  cursor: pointer;
}

.approve-btn { background: #1aae70; }
.reject-btn { background: #e65b5b; }
.approve-btn:disabled,
.reject-btn:disabled { cursor: not-allowed; opacity: .6; }

.reject-panel {
  padding: 16px 24px 20px;
  border-top: 1px solid #edf1f5;
  background: #fffafa;
}

.reject-panel strong { display: block; margin-bottom: 10px; color: #a83636; }
.reject-panel textarea { box-sizing: border-box; width: 100%; margin-bottom: 12px; padding: 9px; border: 1px solid #f0b8b8; border-radius: 5px; resize: vertical; }

.table-wrapper {
  overflow-x: auto;
}

.table-wrapper table {
  width: 100%;
  min-width: 1120px;
  border-collapse: collapse;
  table-layout: fixed;
}

.table-wrapper th,
.table-wrapper td {
  height: 62px;
  padding: 0 14px;
  border-bottom: 1px solid #edf1f5;
  color: #4f5b6d;
  font-size: 13px;
  text-align: left;
}

.table-wrapper th {
  color: #29364a;
  font-weight: 600;
}

.col-id { width: 64px; }
.col-name { width: 22%; }
.col-kind { width: 100px; }
.col-region { width: 96px; }
.col-unit { width: 14%; }
.col-label { width: 100px; }
.col-status { width: 88px; }
.col-time { width: 148px; }
.col-ops { width: 168px; }

tbody tr:hover {
  background: #fafcff;
}

.name-cell {
  overflow: hidden;
  font-weight: 500;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.label-cell,
.intro-cell,
.time-cell {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.type-tag {
  display: inline-block;
  padding: 5px 9px;
  border-radius: 4px;
  white-space: nowrap;
}

.type-tag.tag-platform {
  background: #eaf3ff;
  color: #1677ff;
}

.type-tag.tag-invest {
  background: #fff3e2;
  color: #ee991f;
}

.type-tag.tag-service {
  background: #e9faf8;
  color: #24b6a2;
}

.type-tag.tag-university {
  background: #f1edff;
  color: #7158d9;
}

.type-tag.tag-institute {
  background: #e9f7ff;
  color: #1484b8;
}

.type-tag.tag-enterprise {
  background: #eef8e8;
  color: #528b2d;
}

.type-tag.tag-other {
  background: #f5f1ea;
  color: #8a7045;
}

.type-tag.tag-none {
  background: #eef1f5;
  color: #7b8494;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.status i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.status.online i {
  background: #20b875;
}

.status.offline i {
  background: #efa21c;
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

.operation button:hover {
  text-decoration: underline;
}

.operation span {
  color: #d4dbe4;
}

.state-row {
  height: 120px;
  color: #97a1b0;
  text-align: center;
}

.state-row.error {
  color: #ef4f5d;
}

.retry-btn {
  margin-left: 12px;
  padding: 4px 14px;
  border: 1px solid #ef4f5d;
  border-radius: 4px;
  background: white;
  color: #ef4f5d;
}

.action-error,
.modal-error {
  padding: 10px 25px;
  color: #ef4f5d;
  font-size: 13px;
}

.batch-right {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 17px;
  min-height: 64px;
  padding: 0 25px;
  border-bottom: 1px solid #edf1f5;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 7px;
  min-height: 74px;
  padding: 0 25px;
}

.pagination select {
  width: 105px;
  margin: 0 15px;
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
  cursor: not-allowed;
  opacity: 0.4;
}

.ellipsis {
  padding: 0 4px;
}

.detail-grid,
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
}

.detail-grid label {
  display: block;
  margin-bottom: 6px;
  color: #64748b;
  font-size: 12px;
}

.detail-grid strong {
  color: #1e293b;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.7;
  word-break: break-all;
}

.state-text {
  color: #97a1b0;
  font-size: 14px;
}

.state-text.error {
  color: #dc2626;
}

.form-grid label {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.full {
  grid-column: 1 / -1;
}
</style>
