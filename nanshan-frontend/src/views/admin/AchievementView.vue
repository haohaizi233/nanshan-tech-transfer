<script setup>
import {
  computed,
  onBeforeUnmount,
  reactive,
  ref,
} from 'vue'
import { useRouter } from 'vue-router'

import { api, getToken } from '../../api/client'
import { fetchCachedQuery, invalidateQueryTags } from '../../api/adminQueryCache'
import { useAdminPageLifecycle } from '../../composables/useAdminPageLifecycle.js'
import { useFormOptionsLoader } from '../../composables/useFormOptionsLoader.js'
import { dispatchAdminNotificationRefresh } from '../../utils/adminEvents.js'

defineOptions({ name: 'AchievementView' })
import {
  IMPORT_ACCEPT,
  confirmAndRunAchievementImport,
  readDirectoryFiles,
  snapshotFileList,
  summarizeAchievementImport,
} from '../../utils/importAchievementDocuments.js'
import { resolveContentFormActions } from '../../utils/contentFormActions.js'
import {
  alertDialog,
  closeProgressDialog,
  confirmDialog,
  openProgressDialog,
  updateProgressDialog,
} from '../../utils/appDialog.js'
import { validateEmail, validatePhone } from '../../utils/contactValidation.js'
import { extractAchievementFields, mergeExtractedFields } from '../../utils/extractAchievementFields.js'
import { useAbortable } from '../../api/useAbortable'
import { useAuthStore } from '../../stores/auth.js'
import { reconcileAdminRow, removeAdminRow } from '../../utils/adminRowRefresh.js'
import { useAchievementMeta } from '../../composables/useAchievementMeta.js'

const abortable = useAbortable()
const listChannel = abortable.createChannel('list')
const detailChannel = abortable.createChannel('detail')
const editChannel = abortable.createChannel('edit')
const optionsChannel = abortable.createChannel('options')

const achievements = ref([])

const categories = ref([])
const ownerUsers = ref([])
const organizations = ref([])
const authStore = useAuthStore()
const isPlatformAdmin = computed(() => (authStore.user?.roles || []).includes('admin'))
const router = useRouter()

const { statusOptions, maturityLabel } = useAchievementMeta()

const filters = reactive({
  keyword: '',
  categoryCode: '',
  status: '',
})

const appliedFilters = reactive({
  keyword: '',
  categoryCode: '',
  status: '',
})

const currentPage = ref(1)
const pageSize = ref(10)
const total = ref(0)
const totalPages = ref(1)

const loading = ref(false)
const loadError = ref('')

const exporting = ref(false)
const importingDocs = ref(false)
const importProgress = ref('')
const fileInput = ref(null)
const folderInput = ref(null)

const modalVisible = ref(false)
const modalMode = ref('view')

const viewId = ref('')
const viewDetail = ref(null)
const viewLoading = ref(false)
const viewError = ref('')

const auditItem = ref(null)
const rejectReason = ref('')
const auditError = ref('')
const auditSubmitting = ref(false)

const formVisible = ref(false)
const formMode = ref('create')
const formLoading = ref(false)
const formSaving = ref(false)
const formError = ref('')
const editingId = ref(null)
const formStatus = ref('')
const achievementForm = reactive({
  title: '', categoryId: '', orgId: '', ownerUserId: '', sourceOrgName: '', techIntro: '', techRoute: '',
  maturityLevel: '', maturityDesc: '', pricingMode: '',
  priceMinWan: '', priceMaxWan: '', contactName: '', contactPhone: '', contactEmail: '', contactWechat: '',
  applicationFieldsText: '', inventorNamesText: '', version: null,
})
const formMedia = ref([])
const formSections = ref([])
const formLinks = ref([])
const mediaPreviewUrls = ref({})
const mediaUploading = ref(false)
const formActions = computed(() => resolveContentFormActions({
  kind: 'achievement',
  isPlatformAdmin: isPlatformAdmin.value,
  formMode: formMode.value,
  status: formStatus.value,
}))

const fmtTime = v =>
  v ? String(v).replace('T', ' ').slice(0, 16) : '-'

const fmtCount = v =>
  v === null || v === undefined
    ? '-'
    : Number(v).toLocaleString()

// innovationPoints 兼容两种形态：导入数据 {title, content} 对象、API 自建纯字符串
const fmtPoint = point => {
  if (point && typeof point === 'object') {
    const title = String(point.title || '').trim()
    const content = String(point.content || '')
      .split('\n')
      .map(s => s.trim())
      .filter(Boolean)
      .join('；')
    if (!content) return title
    return title ? `${title}：${content}` : content
  }
  return String(point ?? '')
}

const getStatusClass = status =>
  ({
    published: 'published',
    pending_review: 'reviewing',
    offline: 'offline',
    rejected: 'rejected',
    draft: 'draft',
  }[status] || '')

const fetchList = async ({ background = false } = {}) => {
  const guard = lifecycle.beginRequest('list')
  if (!background) {
    loading.value = true
    loadError.value = ''
  }

  try {
    const res = await listChannel.runDetailed('/admin/achievements', {
      params: {
        page: currentPage.value,
        pageSize: pageSize.value,
        keyword: appliedFilters.keyword.trim(),
        categoryCode: appliedFilters.categoryCode,
        status: appliedFilters.status,
      },
      guestOn401: true,
    })

    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      if (!background) {
        achievements.value = []
        total.value = 0
        totalPages.value = 1
        loadError.value = res.error?.message || '加载失败，请稍后重试'
      }
      return
    }

    const data = res.data
    const list = (data && data.list) || []
    const pages = (data && data.totalPages) || 1

    if (list.length === 0 && currentPage.value > pages) {
      currentPage.value = pages
      return fetchList({ background })
    }

    achievements.value = list
    total.value = (data && data.total) || 0
    totalPages.value = pages
    lifecycle.markLoaded()
  } finally {
    if (!background && lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      loading.value = false
    }
  }
}

const applyAchievementRow = (updated, { created = false } = {}) => {
  const result = reconcileAdminRow(achievements.value, updated, {
    filters: appliedFilters,
    keywordFields: ['title', 'sourceOrgName'],
    page: currentPage.value,
    pageSize: pageSize.value,
    created,
  })
  achievements.value = result.rows
  total.value = Math.max(0, total.value + result.totalDelta)
  totalPages.value = Math.max(1, Math.ceil(total.value / pageSize.value))
  if (currentPage.value > totalPages.value) currentPage.value = totalPages.value
  return currentPage.value > 1 && achievements.value.length === 0 && total.value > 0
}

const refreshAchievementRow = async (id, options = {}) => {
  try {
    const updated = await api(`/admin/achievements/${id}`)
    Object.assign(updated, options.fields || {})
    if (applyAchievementRow(updated, options)) await fetchList()
  } catch (err) {
    if (err.status === 404) {
      const existed = achievements.value.some(row => String(row.id) === String(id))
      achievements.value = removeAdminRow(achievements.value, id)
      if (existed) total.value = Math.max(0, total.value - 1)
      totalPages.value = Math.max(1, Math.ceil(total.value / pageSize.value))
      if (currentPage.value > totalPages.value) currentPage.value = totalPages.value
      if (currentPage.value > 1 && achievements.value.length === 0 && total.value > 0) await fetchList()
      return
    }
    loadError.value = `记录已保存，但列表行刷新失败：${err.message || '请稍后重试'}`
  }
}

const fetchCategories = async () => {
  try {
    const data = await fetchCachedQuery('/achievements/categories', {
      ttlMs: 300_000,
      tags: ['categories'],
    })

    categories.value = (Array.isArray(data) ? data : [])
      .slice()
      .sort((a, b) => (a.sortOrder || 0) - (b.sortOrder || 0))
  } catch {
    categories.value = []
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
    // 保留已有选项，不因搜索瞬时失败清空已选用户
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

const handleSearch = () => {
  Object.assign(appliedFilters, filters)

  currentPage.value = 1

  fetchList()
}

const handleReset = () => {
  Object.assign(filters, {
    keyword: '',
    categoryCode: '',
    status: '',
  })

  Object.assign(appliedFilters, {
    keyword: '',
    categoryCode: '',
    status: '',
  })

  currentPage.value = 1

  fetchList()
}

const changePage = page => {
  if (page === '...') return

  if (
    page < 1 ||
    page > totalPages.value ||
    page === currentPage.value
  ) {
    return
  }

  currentPage.value = page

  fetchList()
}

const handlePageSizeChange = () => {
  currentPage.value = 1

  fetchList()
}

const visiblePages = computed(() => {
  const count = totalPages.value

  if (count <= 7) {
    return Array.from(
      { length: count },
      (_, index) => index + 1
    )
  }

  if (currentPage.value <= 4) {
    return [1, 2, 3, 4, 5, '...', count]
  }

  if (currentPage.value >= count - 3) {
    return [
      1,
      '...',
      count - 4,
      count - 3,
      count - 2,
      count - 1,
      count,
    ]
  }

  return [
    1,
    '...',
    currentPage.value - 1,
    currentPage.value,
    currentPage.value + 1,
    '...',
    count,
  ]
})

const fetchDetail = async id => {
  const guard = lifecycle.beginRequest('detail')
  viewLoading.value = true
  viewError.value = ''

  try {
    const res = await detailChannel.runDetailed('/admin/achievements/' + id, { guestOn401: true })
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      viewError.value = res.error?.message || '加载失败，请稍后重试'
      return
    }
    viewDetail.value = res.data
    ;(viewDetail.value?.media || []).forEach(loadMediaPreview)
  } finally {
    if (lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      viewLoading.value = false
    }
  }
}

const openView = item => {
  modalMode.value = 'view'
  modalVisible.value = true

  viewId.value = item.id
  viewDetail.value = null
  viewError.value = ''

  fetchDetail(item.id)
}

const claimOrganization = async item => {
  const ok = await confirmDialog({
    title: '归属机构',
    message: '确认将该历史成果归属到当前机构？归属后将由本机构统一管理。',
    confirmText: '确认归属',
    tone: 'primary',
  })
  if (!ok) return
  try {
    await api(`/admin/achievements/${item.id}/claim-organization`, {
      method: 'POST', body: { version: item.version },
    })
    await refreshAchievementRow(item.id, { fields: { pendingOrgAssignment: false } })
  } catch (err) {
    loadError.value = err.message || '归属机构失败'
  }
}

const belongsToOrg = (user, orgId) => {
  const id = Number(orgId)
  if ((user.organizationMemberships || []).some(m => Number(m.orgId) === id && m.status === 'active')) return true
  return Number(user.orgId) === id
}

const primaryAdminOrgId = () => {
  const memberships = authStore.user?.organizationMemberships || []
  const admin = memberships.find(m => m.role === 'admin' && m.status === 'active')
  return admin?.orgId || authStore.user?.orgId || ''
}

const usersForSelectedOrg = computed(() => ownerUsers.value.filter(user => belongsToOrg(user, achievementForm.orgId)))

const adminOrgLabel = computed(() => {
  const memberships = authStore.user?.organizationMemberships || []
  const matched = memberships.find(m => Number(m.orgId) === Number(achievementForm.orgId))
  const admin = matched || memberships.find(m => m.role === 'admin' && m.status === 'active')
  return admin?.orgName || authStore.user?.orgName || '当前登录机构'
})

const resetAchievementForm = () => {
  revokeMediaPreviews()
  Object.assign(achievementForm, {
    title: '', categoryId: '', orgId: '', ownerUserId: '', sourceOrgName: '', techIntro: '', techRoute: '',
    maturityLevel: '', maturityDesc: '', pricingMode: '',
    priceMinWan: '', priceMaxWan: '', contactName: '', contactPhone: '', contactEmail: '', contactWechat: '',
    applicationFieldsText: '', inventorNamesText: '', version: null,
  })
  formMedia.value = []
  formSections.value = []
  formLinks.value = []
}

const applyExtractedFields = (sourceText) => {
  const extracted = extractAchievementFields(sourceText, {
    sourceOrgName: achievementForm.sourceOrgName,
    techRoute: achievementForm.techRoute,
    contactName: achievementForm.contactName,
    contactPhone: achievementForm.contactPhone,
    contactEmail: achievementForm.contactEmail,
    contactWechat: achievementForm.contactWechat,
    maturityLevel: achievementForm.maturityLevel,
    pricingMode: achievementForm.pricingMode,
    applicationFields: achievementForm.applicationFieldsText,
    inventorNames: achievementForm.inventorNamesText,
    links: formLinks.value,
  })
  Object.assign(achievementForm, mergeExtractedFields(achievementForm, extracted))
  if (extracted.links && extracted.links.length) formLinks.value = extracted.links
}

const splitIntroFields = () => {
  applyExtractedFields(achievementForm.techIntro)
}

const revokeMediaPreviews = () => {
  Object.values(mediaPreviewUrls.value).forEach((url) => {
    if (url && String(url).startsWith('blob:')) URL.revokeObjectURL(url)
  })
  mediaPreviewUrls.value = {}
}

const mediaSrc = (item) => mediaPreviewUrls.value[item.fileId] || item.previewUrl || ''

const loadMediaPreview = async (item) => {
  const fileId = Number(item?.fileId)
  if (!fileId || mediaPreviewUrls.value[fileId]) return
  try {
    const response = await fetch(`/api/tech-transfer/v1/files/${fileId}`, {
      headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {},
    })
    if (!response.ok) return
    mediaPreviewUrls.value[fileId] = URL.createObjectURL(await response.blob())
  } catch {
    // 无权限或文件失效时仍保留文件名，避免阻断整张表单。
  }
}

const uploadFormMedia = async (event) => {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!files.length || mediaUploading.value) return
  mediaUploading.value = true
  formError.value = ''
  try {
    for (const file of files) {
      const body = new FormData()
      body.append('file', file)
      const response = await fetch('/api/tech-transfer/v1/files', {
        method: 'POST',
        headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {},
        body,
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok || payload.code !== 0) {
        throw new Error((payload && payload.message) || '图片上传失败')
      }
      const uploaded = payload.data || {}
      const fileId = uploaded.id
      formMedia.value.push({
        fileId,
        role: formMedia.value.some((item) => item.role === 'cover') ? 'gallery' : 'cover',
        name: uploaded.name || file.name,
      })
      mediaPreviewUrls.value = {
        ...mediaPreviewUrls.value,
        [fileId]: URL.createObjectURL(file),
      }
    }
  } catch (err) {
    formError.value = err.message || '图片上传失败'
  } finally {
    mediaUploading.value = false
  }
}

const removeFormMedia = (index) => {
  const item = formMedia.value[index]
  if (item && mediaPreviewUrls.value[item.fileId]?.startsWith('blob:')) {
    URL.revokeObjectURL(mediaPreviewUrls.value[item.fileId])
    const next = { ...mediaPreviewUrls.value }
    delete next[item.fileId]
    mediaPreviewUrls.value = next
  }
  formMedia.value.splice(index, 1)
  if (formMedia.value.length && !formMedia.value.some((item) => item.role === 'cover')) {
    formMedia.value[0].role = 'cover'
  }
}

const setCoverMedia = (index) => {
  formMedia.value = formMedia.value.map((item, itemIndex) => ({
    ...item,
    role: itemIndex === index ? 'cover' : 'gallery',
  }))
}

onBeforeUnmount(() => {
  revokeMediaPreviews()
})

const splitText = value => String(value || '').split(/[，,\n]/).map(x => x.trim()).filter(Boolean)

const openCreate = () => {
  ensureFormOptions()
  formMode.value = 'create'
  editingId.value = null
  formStatus.value = ''
  formError.value = ''
  resetAchievementForm()
  if (!isPlatformAdmin.value) {
    achievementForm.orgId = primaryAdminOrgId()
    achievementForm.ownerUserId = authStore.user?.userId || ''
  }
  formVisible.value = true
}

const openEdit = async item => {
  ensureFormOptions()
  resetAchievementForm()
  formMode.value = 'edit'
  editingId.value = item.id
  formStatus.value = item.status || ''
  formError.value = ''
  formLoading.value = true
  formVisible.value = true
  const guard = lifecycle.beginRequest('edit')
  try {
    const res = await editChannel.runDetailed(`/admin/achievements/${item.id}`)
    if (!lifecycle.isCurrentRequest(guard)) return
    if (res.status === 'aborted' || res.status === 'stale') return
    if (res.status === 'error' || res.status === 'timeout') {
      formError.value = res.error?.message || '加载成果详情失败'
      return
    }
    const data = res.data
    if (!data) return
    formStatus.value = data.status || formStatus.value
    Object.assign(achievementForm, {
      title: data.title || '', sourceOrgName: data.sourceOrgName || data.orgName || '', techIntro: data.techIntro || '',
      techRoute: data.techRoute || '', maturityLevel: data.maturityLevel || '',
      maturityDesc: data.maturityDesc || '', pricingMode: data.pricingMode || '',
      priceMinWan: data.priceMinWan ?? '', priceMaxWan: data.priceMaxWan ?? '',
      categoryId: data.categoryId || '', orgId: data.orgId || '', ownerUserId: data.ownerUserId || '',
      contactName: data.contactName || '', contactPhone: data.contactPhone || '',
      contactEmail: data.contactEmail || '', contactWechat: data.contactWechat || '',
      applicationFieldsText: (data.applicationFields || []).join('，'),
      inventorNamesText: (data.inventors || []).map(x => x.name).filter(Boolean).join('，'),
      version: data.version,
    })
    formMedia.value = (data.media || []).map((item) => ({
      fileId: item.fileId,
      role: item.role || 'gallery',
      name: item.name || '',
    }))
    formSections.value = (data.sections || []).map((item) => ({
      code: item.code,
      title: item.title,
      content: item.content || '',
      sortOrder: item.sortOrder,
    }))
    formLinks.value = (data.links || []).map((item) => ({
      type: item.type || 'other',
      label: item.label || '',
      url: item.url || '',
    }))
    applyExtractedFields(achievementForm.techIntro)
    formMedia.value.forEach(loadMediaPreview)
  } finally {
    if (lifecycle.isCurrentRequest(guard, { allowInactive: true })) {
      formLoading.value = false
    }
  }
}

const saveAchievement = async (saveAction = null) => {
  const actions = formActions.value
  if (saveAction === 'draft' && !actions.canSaveDraft) {
    formError.value = '当前状态不能保存为草稿'
    return
  }
  if (saveAction === 'submit' && !actions.canSubmit) {
    formError.value = '当前状态不能提交审核'
    return
  }
  if (saveAction === 'publish' && !actions.canPublish) {
    formError.value = '当前状态不能直接发布'
    return
  }
  if (saveAction == null && !actions.canSaveContent) {
    formError.value = '当前状态不能保存'
    return
  }
  if (formMode.value === 'create' && !achievementForm.categoryId) {
    formError.value = '请选择成果分类'
    return
  }
  if (formMode.value === 'create' && isPlatformAdmin.value && (!achievementForm.orgId || !achievementForm.ownerUserId)) {
    formError.value = '请依次选择分类、所属机构和归属用户'
    return
  }
  if (formMode.value === 'create' && !isPlatformAdmin.value && !achievementForm.orgId) {
    formError.value = '未绑定可管理的机构'
    return
  }
  if (!achievementForm.title.trim()) {
    formError.value = '请输入成果名称'
    return
  }
  const phoneCheck = validatePhone(achievementForm.contactPhone, { required: false, label: '联系电话' })
  if (!phoneCheck.ok) {
    formError.value = phoneCheck.message
    return
  }
  const emailCheck = validateEmail(achievementForm.contactEmail, { required: false, label: '联系邮箱' })
  if (!emailCheck.ok) {
    formError.value = emailCheck.message
    return
  }
  formSaving.value = true
  formError.value = ''
  try {
    const body = { title: achievementForm.title.trim() }
    if (achievementForm.maturityLevel) body.maturityLevel = achievementForm.maturityLevel
    if (achievementForm.pricingMode) body.pricingMode = achievementForm.pricingMode
    if (saveAction) body.saveAction = saveAction
    const optionalTextFields = {
      sourceOrgName: achievementForm.sourceOrgName, techIntro: achievementForm.techIntro,
      techRoute: achievementForm.techRoute, maturityDesc: achievementForm.maturityDesc,
      contactName: achievementForm.contactName, contactPhone: phoneCheck.value,
      contactEmail: emailCheck.value, contactWechat: achievementForm.contactWechat,
    }
    Object.entries(optionalTextFields).forEach(([key, value]) => { if (value.trim()) body[key] = value.trim() })
    if (formMode.value === 'create' || achievementForm.applicationFieldsText.trim()) body.applicationFields = splitText(achievementForm.applicationFieldsText)
    if (achievementForm.categoryId) body.categoryId = Number(achievementForm.categoryId)
    if (achievementForm.orgId) body.orgId = Number(achievementForm.orgId)
    if (isPlatformAdmin.value && achievementForm.ownerUserId) body.ownerUserId = Number(achievementForm.ownerUserId)
    if (achievementForm.priceMinWan !== '') body.priceMinWan = Number(achievementForm.priceMinWan)
    if (achievementForm.priceMaxWan !== '') body.priceMaxWan = Number(achievementForm.priceMaxWan)
    const inventors = splitText(achievementForm.inventorNamesText)
    if (inventors.length) body.inventorRefs = inventors.map((name, index) => ({ name, sortOrder: index }))
    if (formMode.value === 'edit' || formMedia.value.length) {
      body.media = formMedia.value.map((item, index) => ({
        fileId: item.fileId,
        role: item.role || (index === 0 ? 'cover' : 'gallery'),
        sortOrder: index,
      }))
    }
    if (formSections.value.length) {
      body.sections = formSections.value
        .filter((item) => String(item.content || '').trim())
        .map((item, index) => ({
          code: item.code || 'other',
          title: item.title || '其他',
          content: item.content,
          sortOrder: index,
        }))
    }
    if (formLinks.value.length) {
      body.links = formLinks.value
        .filter((item) => String(item.url || '').trim())
        .map((item, index) => ({
          type: item.type || 'other',
          label: item.label || '相关链接',
          url: item.url,
          sortOrder: index,
        }))
    }
    const created = formMode.value === 'create'
    let saved
    if (created) {
      saved = await api('/admin/achievements', { method: 'POST', body })
    } else {
      body.version = achievementForm.version
      await api(`/admin/achievements/${editingId.value}`, { method: 'PATCH', body })
      saved = { id: editingId.value }
    }
    formVisible.value = false
    invalidateQueryTags(['achievements', 'dashboard'])
    dispatchAdminNotificationRefresh('achievement-saved')
    await refreshAchievementRow(saved.id, { created })
  } catch (err) {
    formError.value = err.message || '保存成果失败'
  } finally {
    formSaving.value = false
  }
}

const inventorNames = computed(() => {
  const list =
    (viewDetail.value && viewDetail.value.inventors) || []

  const names = list
    .map(inventor => inventor && inventor.name)
    .filter(Boolean)

  return names.length ? names.join('、') : '-'
})

const innovationPoints = computed(() => {
  const list =
    viewDetail.value && viewDetail.value.innovationPoints

  return Array.isArray(list) ? list.filter(Boolean) : []
})

const contactText = computed(() => {
  const detail = viewDetail.value

  if (!detail) return '-'

  const parts = [
    detail.contactName,
    detail.contactPhone,
    detail.contactEmail,
  ].filter(Boolean)

  return parts.length ? parts.join(' / ') : '-'
})

const openAudit = item => {
  modalMode.value = 'audit'
  auditItem.value = item
  rejectReason.value = ''
  auditError.value = ''

  modalVisible.value = true
}

const closeModal = () => {
  if (modalMode.value === 'audit' && auditSubmitting.value) {
    return
  }

  modalVisible.value = false
}

const handleApprove = async () => {
  if (!auditItem.value || auditSubmitting.value) return

  auditSubmitting.value = true
  auditError.value = ''

  try {
    await api(
      `/admin/achievements/${auditItem.value.id}/approve`,
      {
        method: 'POST',
        body: {
          version: auditItem.value.version,
        },
      }
    )

    modalVisible.value = false
    invalidateQueryTags(['achievements', 'dashboard'])
    dispatchAdminNotificationRefresh('achievement-approved')
    await refreshAchievementRow(auditItem.value.id)
  } catch (err) {
    auditError.value = err.message || '操作失败，请稍后重试'
  } finally {
    auditSubmitting.value = false
  }
}

const handleReject = async () => {
  if (!auditItem.value || auditSubmitting.value) return

  if (!rejectReason.value.trim()) {
    auditError.value = '请填写驳回原因'
    return
  }

  auditSubmitting.value = true
  auditError.value = ''

  try {
    await api(
      `/admin/achievements/${auditItem.value.id}/reject`,
      {
        method: 'POST',
        body: {
          version: auditItem.value.version,
          reason: rejectReason.value.trim(),
        },
      }
    )

    modalVisible.value = false
    invalidateQueryTags(['achievements', 'dashboard'])
    dispatchAdminNotificationRefresh('achievement-approved')
    await refreshAchievementRow(auditItem.value.id)
  } catch (err) {
    auditError.value = err.message || '操作失败，请稍后重试'
  } finally {
    auditSubmitting.value = false
  }
}

const downloadAchievement = item => {
  const content = [
    `成果编号：${item.id}`,
    `成果名称：${item.title}`,
    `所属分类：${item.categoryName || '-'}`,
    `发布单位：${item.orgName || '-'}`,
    `状态：${item.statusLabel || '-'}`,
    `成果简介：${item.techIntro || ''}`,
  ].join('\n')

  const blob = new Blob(
    [content],
    {
      type: 'text/plain;charset=utf-8',
    }
  )

  const url = URL.createObjectURL(blob)

  const link = document.createElement('a')

  link.href = url
  link.download = `${item.title}.txt`

  link.click()

  URL.revokeObjectURL(url)
}

const offlineAchievement = async item => {
  const ok = await confirmDialog({
    title: '下架成果',
    message: '确认下架该成果？下架后将不再对外展示。',
    confirmText: '确认下架',
    tone: 'danger',
  })
  if (!ok) return
  try {
    await api(`/admin/achievements/${item.id}/offline`, {
      method: 'POST',
      body: { version: item.version },
    })
    invalidateQueryTags(['achievements', 'dashboard'])
    dispatchAdminNotificationRefresh('achievement-offline')
    await refreshAchievementRow(item.id)
  } catch (err) {
    await alertDialog({ title: '下架失败', message: err.message || '请稍后重试' })
  }
}

const openFilePicker = () => {
  if (importingDocs.value) return
  fileInput.value?.click()
}

const openFolderPicker = async () => {
  if (importingDocs.value) return
  if (typeof window.showDirectoryPicker === 'function') {
    try {
      const dir = await window.showDirectoryPicker({ mode: 'read' })
      await runImportFlow(await readDirectoryFiles(dir))
    } catch (error) {
      if (error?.name === 'AbortError') return
      await alertDialog({ title: '导入失败', message: error.message || '无法读取文件夹' })
    }
    return
  }
  folderInput.value?.click()
}

const importDocuments = async event => {
  const files = snapshotFileList(event.target.files)
  event.target.value = ''
  await runImportFlow(files)
}

const runImportFlow = async files => {
  if (!files?.length || importingDocs.value) return
  importingDocs.value = true
  try {
    const data = await confirmAndRunAchievementImport(files, {
      api,
      confirmDialog,
      openProgressDialog,
      updateProgressDialog,
      closeProgressDialog,
    })
    if (!data) return
    await alertDialog({
      title: '导入完成',
      message: summarizeAchievementImport(data) + '。可在导入暂存页预览并发布。',
    })
    router.push('/admin/achievement-imports')
  } catch (error) {
    await alertDialog({
      title: error.code === 'NO_IMPORT_FILES' ? '未找到可导入文件' : '导入失败',
      message: error.message || '请检查文件后重试',
    })
  } finally {
    importingDocs.value = false
    importProgress.value = ''
  }
}

const exportData = async () => {
  if (exporting.value) return

  exporting.value = true

  try {
    const size = 50
    const rows = []
    let total = 0

    for (let page = 1; page <= 20; page += 1) {
      const data = await api('/admin/achievements', {
        params: {
          page,
          pageSize: size,
          keyword: appliedFilters.keyword.trim(),
          categoryCode: appliedFilters.categoryCode,
          status: appliedFilters.status,
        },
      })

      const list = (data && data.list) || []

      total = Number(data?.total || 0)
      rows.push(...list)

      if (list.length < size) break

      if (data.total && rows.length >= data.total) break
    }

    if (total > rows.length) {
      await alertDialog({
        title: '导出提示',
        message: '导出数据超过1000条上限，仅导出前1000条。如需完整数据请缩小筛选范围或联系管理员。',
      })
    }

    const header = [
      'ID',
      '成果名称',
      '所属分类',
      '发布单位',
      '提交人',
      '状态',
      '浏览量',
      '创建时间',
    ]

    const body = rows.map(item => [
      item.id,
      item.title,
      item.categoryName || '-',
      item.orgName || '-',
      item.submitterName || item.submitterUserNo || '-',
      item.statusLabel || '-',
      item.viewCount ?? 0,
      fmtTime(item.createdAt),
    ])

    const escapeCsv = value => {
      const text = String(value ?? '')
        .replaceAll('"', '""')

      return `"${text}"`
    }

    const csv = [header, ...body]
      .map(row => row.map(escapeCsv).join(','))
      .join('\n')

    const blob = new Blob(
      ['\uFEFF' + csv],
      {
        type: 'text/csv;charset=utf-8',
      }
    )

    const url = URL.createObjectURL(blob)

    const link = document.createElement('a')

    link.href = url
    link.download = '成果列表.csv'

    link.click()

    URL.revokeObjectURL(url)
  } catch (err) {
    await alertDialog({
      title: '导出失败',
      message: err.message || '请稍后重试',
    })
  } finally {
    exporting.value = false
  }
}

const lifecycle = useAdminPageLifecycle({
  name: 'AchievementView',
  staleMs: 30_000,
  invalidateTags: ['achievements', 'categories'],
  onLoad: () => Promise.all([fetchList(), fetchCategories()]),
  onRevalidate: () => fetchList({ background: true }),
  onDeactivateCleanup: ({ securityReset } = {}) => {
    modalVisible.value = false
    formVisible.value = false
    viewId.value = ''
    viewDetail.value = null
    viewLoading.value = false
    viewError.value = ''
    auditItem.value = null
    rejectReason.value = ''
    auditError.value = ''
    auditSubmitting.value = false
    listChannel.abort()
    detailChannel.abort()
    editChannel.abort()
    optionsChannel.abort()
    if (securityReset) {
      achievements.value = []
      total.value = 0
      totalPages.value = 1
      loadError.value = ''
      ownerUsers.value = []
      organizations.value = []
    }
  },
})
</script>

<template>
  <div class="achievement-page">

    <section class="filter-card">
      <div class="filter-grid">

        <div class="filter-item">
          <label>关键词</label>

          <input
            v-model="filters.keyword"
            type="text"
            placeholder="请输入成果名称/关键词"
            @keyup.enter="handleSearch"
          />
        </div>

        <div class="filter-item">
          <label>分类</label>

          <select v-model="filters.categoryCode" @change="handleSearch">
            <option value="">
              请选择分类
            </option>

            <option
              v-for="item in categories"
              :key="item.code"
              :value="item.code"
            >
              {{ item.name }}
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
              v-for="item in statusOptions"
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
            class="primary-button"
            @click="handleSearch"
          >
            查询
          </button>

          <button
            type="button"
            class="default-button"
            @click="handleReset"
          >
            重置
          </button>
        </div>

        <div class="right-actions">
          <template v-if="isPlatformAdmin">
            <input ref="fileInput" class="hidden-file" type="file" :accept="IMPORT_ACCEPT" multiple @change="importDocuments" />
            <input ref="folderInput" class="hidden-file" type="file" webkitdirectory directory multiple @change="importDocuments" />
            <button type="button" class="primary-button" :disabled="importingDocs" @click="openFilePicker">{{ importingDocs ? (importProgress || '导入中…') : '选择文件' }}</button>
            <button type="button" class="default-button" :disabled="importingDocs" @click="openFolderPicker">导入文件夹</button>
            <button type="button" class="default-button" @click="router.push('/admin/achievement-imports')">导入暂存</button>
          </template>
          <button type="button" class="primary-button" @click="openCreate">新增成果</button>
          <button
            type="button"
            class="default-button"
            :disabled="exporting"
            @click="exportData"
          >
            {{ exporting ? '导出中…' : '⇩ 导出' }}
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
              <th>ID</th>
              <th class="name-column">
                成果名称
              </th>
              <th>所属分类</th>
              <th>发布单位/团队</th>
              <th>提交人</th>
              <th>状态</th>
              <th>浏览量</th>
              <th>创建时间</th>
              <th class="operation-column">
                操作
              </th>
            </tr>
          </thead>

          <tbody>

            <tr v-if="loading">
              <td colspan="9" class="empty">
                加载中…
              </td>
            </tr>

            <tr v-else-if="loadError">
              <td colspan="9" class="error-cell">
                <div class="table-error">
                  <p>{{ loadError }}</p>

                  <button
                    type="button"
                    class="retry-button"
                    @click="fetchList"
                  >
                    重试
                  </button>
                </div>
              </td>
            </tr>

            <template v-else>

              <tr
                v-for="item in achievements"
                :key="item.id"
              >
                <td>
                  {{ item.id }}
                </td>

                <td
                  class="achievement-name"
                  :title="item.title"
                >
                  {{ item.title }}
                </td>

                <td>
                  {{ item.categoryName || '-' }}
                </td>

                <td
                  class="organization"
                  :title="item.orgName"
                >
                  {{ item.orgName || '-' }}
                </td>

                <td>
                  {{
                    item.submitterName ||
                      item.submitterUserNo ||
                      '-'
                  }}
                </td>

                <td>
                  <span
                    class="status"
                    :class="
                      getStatusClass(item.status)
                    "
                  >
                    <i></i>

                    {{ item.statusLabel }}
                  </span>
                </td>

                <td>
                  {{ fmtCount(item.viewCount) }}
                </td>

                <td class="created-time">
                  {{ fmtTime(item.createdAt) }}
                </td>

                <td>
                  <div class="operation-buttons">
                    <button type="button" @click="openEdit(item)">编辑</button>
                    <span>|</span>

                    <template v-if="item.pendingOrgAssignment">
                      <button type="button" @click="claimOrganization(item)">归属本机构</button>
                      <span>|</span>
                    </template>

                    <button
                      type="button"
                      @click="openView(item)"
                    >
                      查看
                    </button>

                    <span>|</span>

                    <button
                      v-if="
                        isPlatformAdmin && item.status === 'pending_review'
                      "
                      type="button"
                      @click="openAudit(item)"
                    >
                      审核
                    </button>

                    <span
                      v-if="
                        isPlatformAdmin && item.status === 'pending_review'
                      "
                    >
                      |
                    </span>

                    <button
                      type="button"
                      @click="
                        downloadAchievement(item)
                      "
                    >
                      下载
                    </button>

                    <span v-if="item.status === 'published'">|</span>

                    <button
                      v-if="item.status === 'published'"
                      type="button"
                      @click="offlineAchievement(item)"
                    >
                      下架
                    </button>

                  </div>
                </td>
              </tr>

              <tr v-if="achievements.length === 0">
                <td colspan="9" class="empty">
                  暂无符合条件的成果
                </td>
              </tr>

            </template>

          </tbody>
        </table>
        </SmartTable>

      </div>


      <div class="pagination">

        <div class="total">
          共 {{ total }} 条
        </div>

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
          class="page-button"
          :disabled="currentPage === 1"
          @click="
            changePage(currentPage - 1)
          "
        >
          ‹
        </button>

        <template
          v-for="(page, index) in visiblePages"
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
            class="page-button"
            :class="{
              active:
                page === currentPage
            }"
            @click="changePage(page)"
          >
            {{ page }}
          </button>

        </template>

        <button
          type="button"
          class="page-button"
          :disabled="
            currentPage === totalPages
          "
          @click="
            changePage(currentPage + 1)
          "
        >
          ›
        </button>

      </div>

    </section>


    <BaseModal
      :visible="formVisible"
      :title="formMode === 'create' ? '新增成果' : '编辑成果'"
      :badge="formMode === 'edit' && formActions.statusLabel ? formActions.statusLabel : ''"
      width="880px"
      :busy="formSaving"
      :body-class="['form-content', { 'org-admin-form': !isPlatformAdmin }]"
      @close="formVisible = false"
    >
          <p v-if="formLoading" class="modal-state">加载中…</p>
          <template v-else>
            <section class="form-section">
              <h4>基本信息</h4>
              <label>成果名称 *</label><input v-model="achievementForm.title" placeholder="请输入成果名称" />
              <div v-if="!isPlatformAdmin" class="form-grid">
                <div>
                  <label>所属机构</label>
                  <select v-if="organizations.length > 1" v-model="achievementForm.orgId">
                    <option v-for="item in organizations" :key="item.id" :value="item.id">{{ item.name }}</option>
                  </select>
                  <input v-else :value="adminOrgLabel" disabled />
                </div>
                <div>
                  <label>归属用户</label>
                  <input :value="authStore.user?.displayName || authStore.user?.userNo || '当前登录账号'" disabled />
                </div>
                <div>
                  <label>分类 *</label>
                  <select v-model="achievementForm.categoryId"><option value="">请选择分类</option><option v-for="item in categories" :key="item.id" :value="item.id">{{ item.name }}</option></select>
                </div>
                <div>
                  <label>来源单位</label>
                  <input v-model="achievementForm.sourceOrgName" placeholder="选填" />
                </div>
              </div>
              <div v-else class="form-grid">
                <div>
                  <label>分类 *</label>
                  <select v-model="achievementForm.categoryId"><option value="">请选择分类</option><option v-for="item in categories" :key="item.id" :value="item.id">{{ item.name }}</option></select>
                </div>
                <div>
                  <label>所属机构 *</label>
                  <select v-model="achievementForm.orgId" @change="achievementForm.ownerUserId = ''"><option value="">请选择机构</option><option v-for="item in organizations" :key="item.id" :value="item.id">{{ item.name }}</option></select>
                </div>
                <div>
                  <label>归属用户 *</label>
                  <div v-if="ownerUsersTotal > 200 || ownerUserQuery" style="display:flex;gap:6px;margin-bottom:6px">
                    <input v-model="ownerUserQuery" placeholder="搜索归属用户…" @keyup.enter="searchOwnerUsers()" />
                    <button type="button" class="btn-outline" :disabled="ownerUsersSearching" @click="searchOwnerUsers()">
                      {{ ownerUsersSearching ? '搜索中' : '筛选' }}
                    </button>
                  </div>
                  <select v-model="achievementForm.ownerUserId" :disabled="!achievementForm.orgId"><option value="">请先选择机构</option><option v-for="item in usersForSelectedOrg" :key="item.userId" :value="item.userId">{{ item.displayName || item.userNo }}</option></select>
                </div>
                <div>
                  <label>来源单位</label>
                  <input v-model="achievementForm.sourceOrgName" placeholder="选填" />
                </div>
              </div>
            </section>

            <section class="form-section">
              <div class="form-section-head">
                <h4>成果介绍</h4>
                <button type="button" class="text-button" :disabled="formSaving" @click="splitIntroFields">从简介识别字段</button>
              </div>
              <label>技术简介</label><textarea v-model="achievementForm.techIntro" rows="5" placeholder="成果说明。联系邮箱、电话、个人网站会自动拆到对应字段。"></textarea>
              <label>技术路线</label><textarea v-model="achievementForm.techRoute" rows="3"></textarea>
              <template v-if="formSections.length">
                <div v-for="(section, index) in formSections" :key="section.code + index">
                  <label>{{ section.title || '扩展内容' }}</label>
                  <textarea v-model="section.content" rows="3"></textarea>
                </div>
              </template>
            </section>

            <section class="form-section">
              <div class="form-section-head">
                <h4>配图</h4>
                <label class="upload-btn">
                  {{ mediaUploading ? '上传中…' : '+ 添加图片' }}
                  <input type="file" accept="image/*" multiple :disabled="mediaUploading || formSaving" @change="uploadFormMedia" />
                </label>
              </div>
              <p v-if="!formMedia.length" class="form-hint">导入或手工上传的封面、成果图会显示在这里，可设封面或删除。</p>
              <div v-else class="media-grid">
                <figure v-for="(item, index) in formMedia" :key="item.fileId" class="media-card">
                  <img v-if="mediaSrc(item)" :src="mediaSrc(item)" :alt="item.name || '成果图片'" width="148" height="110" loading="lazy" />
                  <div v-else class="media-fallback">{{ item.name || '图片加载中' }}</div>
                  <figcaption>
                    <button type="button" class="text-button" @click="setCoverMedia(index)">{{ item.role === 'cover' ? '封面图' : '设为封面' }}</button>
                    <button type="button" class="text-button danger" @click="removeFormMedia(index)">删除</button>
                  </figcaption>
                </figure>
              </div>
            </section>

            <section class="form-section">
              <h4>转化信息</h4>
              <div class="form-grid"><div><label>成熟度</label><select v-model="achievementForm.maturityLevel"><option value="">未填写</option><option value="01_idea">概念阶段</option><option value="02_lab">实验室验证</option><option value="03_pilot_ready">可中试</option><option value="04_pilot_done">中试完成</option><option value="05_mass_ready">量产准备</option></select></div><div><label>定价方式</label><select v-model="achievementForm.pricingMode"><option value="">未填写</option><option value="negotiable">面议</option><option value="license">许可</option><option value="transfer">转让</option><option value="cooperation">合作</option><option value="other">其他</option></select></div></div>
              <div class="form-grid"><div><label>最低报价（万元）</label><input v-model="achievementForm.priceMinWan" type="number" min="0" /></div><div><label>最高报价（万元）</label><input v-model="achievementForm.priceMaxWan" type="number" min="0" /></div></div>
              <label>应用领域（逗号分隔）</label><input v-model="achievementForm.applicationFieldsText" />
            </section>

            <section class="form-section">
              <h4>联系与完成人</h4>
              <label>发明人（逗号分隔）</label><input v-model="achievementForm.inventorNamesText" />
              <div class="form-grid"><div><label>联系人</label><input v-model="achievementForm.contactName" /></div><div><label>联系电话</label><input v-model="achievementForm.contactPhone" /></div></div>
              <div class="form-grid"><div><label>联系邮箱</label><input v-model="achievementForm.contactEmail" /></div><div><label>微信</label><input v-model="achievementForm.contactWechat" /></div></div>
              <div v-if="formLinks.length" class="link-list">
                <label>相关链接</label>
                <p v-for="(link, index) in formLinks" :key="link.url + index" class="link-row">
                  <input v-model="link.label" class="link-label" placeholder="名称" />
                  <input v-model="link.url" placeholder="https://" />
                </p>
              </div>
            </section>
            <p v-if="formActions.hint" class="form-action-hint">{{ formActions.hint }}</p>
            <p v-if="formOptionsLoader.status.value === 'loading'" class="muted">正在加载机构与用户选项…</p>
            <div v-else-if="formOptionsLoader.status.value === 'failed'" class="audit-error" style="display:flex;align-items:center;gap:8px">
              <span>{{ formOptionsLoader.error.value }}</span>
              <button type="button" class="btn-outline" @click="formOptionsLoader.retry()">重试加载选项</button>
            </div>
            <p v-if="formError" class="audit-error">{{ formError }}</p>
          </template>
      <template #footer>
        <button type="button" class="default-btn" :disabled="formSaving" @click="formVisible = false">取消</button>
        <button v-if="formActions.canSaveDraft" type="button" class="default-btn" :disabled="formLoading || formSaving" @click="saveAchievement('draft')">{{ formSaving ? '保存中…' : '保存草稿' }}</button>
        <button v-if="formActions.canSaveContent" type="button" class="primary-btn" :disabled="formLoading || formSaving" @click="saveAchievement(null)">{{ formSaving ? '保存中…' : '保存修改' }}</button>
        <button v-if="formActions.canPublish" type="button" class="primary-btn" :disabled="formLoading || formSaving" @click="saveAchievement('publish')">{{ formSaving ? '保存中…' : '直接发布' }}</button>
        <button v-if="formActions.canSubmit" type="button" class="primary-btn" :disabled="formLoading || formSaving" @click="saveAchievement('submit')">{{ formSaving ? '保存中…' : '提交审核' }}</button>
      </template>
    </BaseModal>

    <BaseModal
      :visible="modalVisible"
      :title="modalMode === 'view' ? '成果详情' : '成果审核'"
      size="xl"
      :busy="modalMode === 'audit' && auditSubmitting"
      @close="closeModal"
    >


        <div
          v-if="modalMode === 'view'"
          class="detail-content"
        >
          <div v-if="viewLoading" class="modal-state">
            加载中…
          </div>

          <div
            v-else-if="viewError"
            class="modal-state error"
          >
            <p>{{ viewError }}</p>

            <button
              type="button"
              class="retry-button"
              @click="fetchDetail(viewId)"
            >
              重试
            </button>
          </div>

          <template v-else-if="viewDetail">
            <div class="detail-hero">
              <h4 class="detail-hero-title">{{ viewDetail.title }}</h4>
              <div class="detail-hero-badges">
                <span class="detail-chip">编号 #{{ viewDetail.id }}</span>
                <span v-if="viewDetail.categoryName" class="detail-chip">{{ viewDetail.categoryName }}</span>
                <span v-if="viewDetail.statusLabel" class="detail-chip status">{{ viewDetail.statusLabel }}</span>
                <span class="detail-chip">浏览 {{ fmtCount(viewDetail.viewCount) }}</span>
              </div>
            </div>

            <div class="detail-meta-card">
              <div>
                <label>发布单位</label>
                <p>{{ viewDetail.orgName || '-' }}</p>
              </div>
              <div>
                <label>提交人</label>
                <p>{{ viewDetail.submitterName || viewDetail.submitterUserNo || '-' }}</p>
              </div>
              <div>
                <label>成熟度</label>
                <p>{{ maturityLabel(viewDetail.maturityLevel) }}</p>
              </div>
              <div>
                <label>发明人</label>
                <p>{{ inventorNames }}</p>
              </div>
              <div class="full">
                <label>联系方式</label>
                <p>{{ contactText }}</p>
              </div>
            </div>

            <div class="detail-section">
              <h4 class="detail-section-title">创新点</h4>
              <ul v-if="innovationPoints.length" class="point-list">
                <li
                  v-for="(point, index) in innovationPoints"
                  :key="point?.id ?? `pt-${index}`"
                >
                  {{ fmtPoint(point) }}
                </li>
              </ul>
              <p v-else class="detail-empty">-</p>
            </div>

            <div class="detail-section">
              <h4 class="detail-section-title">成果简介</h4>
              <p class="detail-prose">{{ viewDetail.techIntro || '-' }}</p>
            </div>

            <div v-if="viewDetail.techRoute" class="detail-section">
              <h4 class="detail-section-title">技术路线</h4>
              <p class="detail-prose">{{ viewDetail.techRoute }}</p>
            </div>

            <div v-if="viewDetail.media && viewDetail.media.length" class="detail-section">
              <h4 class="detail-section-title">成果图片</h4>
              <div class="media-grid">
                <figure v-for="item in viewDetail.media" :key="item.fileId" class="media-card">
                  <img v-if="mediaSrc(item)" :src="mediaSrc(item)" :alt="item.name || '成果图片'" width="148" height="110" loading="lazy" />
                  <div v-else class="media-fallback">{{ item.name || '图片' }}</div>
                </figure>
              </div>
            </div>
          </template>
        </div>


        <div
          v-else
          class="audit-content"
        >
          <div class="audit-name">
            {{ auditItem.title }}
          </div>

          <p>
            当前状态：
            <strong>
              {{ auditItem.statusLabel }}
            </strong>
          </p>

          <p class="audit-tip">
            请确认该成果内容是否符合平台发布要求，驳回时需填写原因。
          </p>

          <div class="modal-form-item">
            <label>驳回原因 *</label>

            <textarea
              v-model="rejectReason"
              rows="4"
              placeholder="请填写驳回原因"
            ></textarea>
          </div>

          <p
            v-if="auditError"
            class="audit-error"
          >
            {{ auditError }}
          </p>
        </div>


      <template #footer>
        <button
          type="button"
          class="default-btn"
          :disabled="
            modalMode === 'audit' && auditSubmitting
          "
          @click="closeModal"
        >
          取消
        </button>

        <template
          v-if="modalMode === 'audit'"
        >
          <button
            type="button"
            class="reject-btn"
            :disabled="auditSubmitting"
            @click="handleReject"
          >
            审核驳回
          </button>

          <button
            type="button"
            class="primary-btn"
            :disabled="auditSubmitting"
            @click="handleApprove"
          >
            审核通过
          </button>
        </template>
      </template>
    </BaseModal>

  </div>
</template>

<style scoped>
.achievement-page {
  width: 100%;
}

.filter-card,
.table-card {
  border: 1px solid #e8edf4;
  border-radius: 11px;
  background: #ffffff;
  box-shadow:
    0 2px 14px rgba(40, 72, 110, 0.07);
}

.filter-card {
  padding: 25px 27px;
}

.filter-grid {
  display: grid;
  grid-template-columns:
    1.35fr
    1fr
    1fr
    auto
    auto;

  align-items: end;
  gap: 20px 28px;
}

.filter-item label {
  display: block;
  margin-bottom: 9px;
  color: #273347;
  font-size: 14px;
  font-weight: 600;
}

.filter-item input,
.filter-item select,
.pagination select {
  width: 100%;
  height: 40px;
  padding: 0 13px;
  outline: none;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  background: #ffffff;
  color: #4c596b;
}

.filter-item input:focus,
.filter-item select:focus {
  border-color: #1677ff;
}

.filter-actions,
.right-actions {
  display: flex;
  gap: 12px;
}

.right-actions {
  justify-content: flex-end;
}

.primary-button,
.default-button,
.reject-button {
  height: 40px;
  padding: 0 25px;
  border-radius: 5px;
  font-size: 14px;
}

.primary-button {
  border: 1px solid #1677ff;
  background: #1677ff;
  color: white;
}

.primary-button:hover {
  background: #0869e8;
}

.default-button {
  border: 1px solid #dce4ee;
  background: #ffffff;
  color: #4c596a;
}

.default-button:hover {
  border-color: #9fc6ff;
  color: #1677ff;
}

.reject-button {
  border: 1px solid #ff5964;
  background: white;
  color: #ef4350;
}

.primary-button:disabled,
.default-button:disabled,
.reject-button:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.file-button {
  position: relative;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  cursor: pointer;
}

.file-button input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}

.file-button.disabled {
  pointer-events: none;
  opacity: 0.55;
}

.hidden-file {
  position: fixed;
  left: 0;
  top: 0;
  width: 0;
  height: 0;
  opacity: 0;
}

.table-card {
  margin-top: 14px;
  overflow: hidden;
}

.table-wrapper {
  overflow-x: auto;
}

table {
  width: 100%;
  min-width: 1150px;
  border-collapse: collapse;
  table-layout: fixed;
}

th,
td {
  height: 64px;
  padding: 0 14px;
  border-bottom: 1px solid #edf1f5;
  color: #4e5969;
  font-size: 13px;
  text-align: left;
  vertical-align: middle;
}

th {
  height: 64px;
  background: #ffffff;
  color: #273347;
  font-weight: 600;
}

th:nth-child(1) {
  width: 135px;
}

.name-column {
  width: 210px;
}

th:nth-child(3) {
  width: 95px;
}

th:nth-child(4) {
  width: 155px;
}

th:nth-child(5) {
  width: 110px;
}

th:nth-child(6) {
  width: 90px;
}

th:nth-child(7) {
  width: 70px;
}

th:nth-child(8) {
  width: 135px;
}

.operation-column {
  width: 150px;
}

tbody tr:hover {
  background: #fafcff;
}

.achievement-name,
.organization {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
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

.status.published i {
  background: #22bd7a;
}

.status.reviewing {
  padding: 5px 8px;
  border-radius: 4px;
  background: #ebf3ff;
  color: #317de9;
}

.status.reviewing i {
  background: #317de9;
}

.status.offline {
  padding: 5px 8px;
  border-radius: 4px;
  background: #fff0f2;
  color: #f25763;
}

.status.offline i {
  background: #f25763;
}

.status.rejected {
  padding: 5px 8px;
  border-radius: 4px;
  background: #fff0f2;
  color: #f25763;
}

.status.rejected i {
  background: #f25763;
}

.status.draft {
  padding: 5px 8px;
  border-radius: 4px;
  background: #f1f3f7;
  color: #86909c;
}

.status.draft i {
  background: #86909c;
}

.created-time {
  white-space: nowrap;
}

.operation-buttons {
  display: flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}

.operation-buttons button {
  padding: 0;
  border: 0;
  background: transparent;
  color: #1677ff;
  font-size: 12px;
}

.operation-buttons button:hover {
  text-decoration: underline;
}

.operation-buttons span {
  color: #d4dbe5;
}

.empty {
  height: 180px;
  color: #a0a9b5;
  text-align: center;
}

.table-error {
  padding: 34px 0;
  color: #ef4350;
  text-align: center;
}

.table-error p {
  margin: 0 0 14px;
}

.retry-button {
  height: 34px;
  padding: 0 20px;
  border: 1px solid #dce4ee;
  border-radius: 5px;
  background: #ffffff;
  color: #4c596a;
  font-size: 13px;
}

.retry-button:hover {
  border-color: #9fc6ff;
  color: #1677ff;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 74px;
  padding: 12px 24px;
}

.pagination .total {
  margin-right: 14px;
}

.pagination select {
  width: 110px;
  margin-right: 8px;
}

.page-button {
  min-width: 38px;
  height: 38px;
  padding: 0 11px;
  border: 1px solid #dfe5ed;
  border-radius: 5px;
  background: white;
  color: #344154;
}

.page-button.active {
  border-color: #1677ff;
  background: #1677ff;
  color: white;
}

.page-button:disabled {
  cursor: not-allowed;
  opacity: 0.4;
}

.ellipsis {
  padding: 0 6px;
}


.form-action-hint {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 12px;
  line-height: 1.6;
}

.detail-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px 24px;
}

.detail-hero {
  padding: 16px 20px;
  border: 1px solid #e2ebf8;
  border-radius: 10px;
  background: linear-gradient(180deg, #f8fbff 0%, #f3f7fd 100%);
}

.detail-hero-title {
  margin: 0 0 10px;
  color: #0f172a;
  font-size: 17px;
  font-weight: 700;
  line-height: 1.45;
}

.detail-hero-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.detail-chip {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border: 1px solid #dce5f2;
  border-radius: 999px;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
}

.detail-chip.status {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
  font-weight: 600;
}

.detail-meta-card {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 20px;
  padding: 16px 20px;
  border: 1px solid #e8eef5;
  border-radius: 10px;
  background: #f8fafc;
}

.detail-section {
  padding: 16px 20px;
  border: 1px solid #e8eef5;
  border-radius: 10px;
  background: #ffffff;
}

.detail-section-title {
  margin: 0 0 10px;
  padding-left: 10px;
  border-left: 3px solid #1677ff;
  color: #0f172a;
  font-size: 14px;
  font-weight: 600;
}

.detail-prose {
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.8 !important;
}

.detail-empty {
  color: #94a3b8;
}

.detail-content label,
.modal-form-item label {
  display: block;
  margin-bottom: 4px;
  color: #64748b;
  font-size: 12px;
  font-weight: 500;
}

.detail-content p {
  margin: 0;
  color: #1e293b;
  font-size: 13.5px;
  line-height: 1.65;
}

.full {
  grid-column: 1 / -1;
}

.point-list {
  margin: 0;
  padding-left: 18px;
  color: #344153;
  line-height: 1.8;
}

.modal-state {
  grid-column: 1 / -1;
  padding: 40px 0;
  color: #8b96a5;
  font-size: 14px;
  text-align: center;
}

.modal-state.error {
  color: #ef4350;
}

.modal-state .retry-button {
  margin-top: 14px;
}

.modal textarea {
  height: auto;
  padding-top: 10px;
  resize: vertical;
}

.audit-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 28px 26px;
}

.audit-name {
  margin-bottom: 20px;
  color: #1e2939;
  font-size: 18px;
  font-weight: 600;
}

.audit-tip {
  color: #8b96a5;
}

.audit-content .modal-form-item {
  margin-top: 20px;
}

.audit-error {
  margin: 14px 0 0;
  color: #ef4350;
  font-size: 13px;
}

@media (max-width: 1500px) {
  .filter-grid {
    grid-template-columns:
      1.2fr
      1fr
      1fr
      auto
      auto;

    gap: 18px 20px;
  }
}
:deep(.form-content label) { display: block; margin: 12px 0 6px; }
:deep(.form-content input[type='checkbox']) { width: auto; margin: 0; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px 16px; }
.form-section { margin-bottom: 16px; padding: 16px 20px; border: 1px solid #e2ecfc; border-radius: 12px; background: #f8fbff; }
.form-section:last-of-type { margin-bottom: 4px; }
.form-section h4 { margin: 0 0 6px; padding-left: 10px; border-left: 3px solid #1677ff; color: #0f172a; font-size: 14px; font-weight: 600; }
.form-section-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 4px; }
.form-section-head h4 { margin-bottom: 0; }
.form-section-head .text-button { padding: 4px 10px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; font-size: 12px; font-weight: 500; }
.form-section-head .text-button:hover { background: #dbeafe; }
.form-hint { margin: 6px 0 10px; color: #7a879a; font-size: 12px; }
.text-button { border: 0; background: transparent; color: #1677ff; font: inherit; font-size: 13px; cursor: pointer; }
.text-button.danger { color: #d64545; }
.upload-btn { position: relative; overflow: hidden; margin: 0; color: #1677ff; font-size: 13px; cursor: pointer; }
.upload-btn input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.media-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(148px, 1fr)); gap: 12px; }
.media-card { margin: 0; overflow: hidden; border: 1px solid #e5ebf3; border-radius: 8px; background: #f7f9fc; }
.media-card img, .media-fallback { display: block; width: 100%; height: 110px; object-fit: cover; aspect-ratio: 148 / 110; }
.media-fallback { display: flex; align-items: center; justify-content: center; padding: 8px; color: #7a879a; font-size: 12px; text-align: center; }
.media-card figcaption { display: flex; justify-content: space-between; padding: 6px 8px; }
.link-list { margin-top: 8px; }
.link-row { display: grid; grid-template-columns: 120px 1fr; gap: 8px; margin: 0 0 8px; }
.link-label { max-width: 120px; }
</style>
