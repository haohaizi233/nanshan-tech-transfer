import { reactive, ref } from 'vue'
import { getSessionGeneration } from '../api/client.js'
import { authorizationEpoch } from '../utils/adminAccess.js'

/**
 * Reusable admin list pagination, filter state, request-generation guard, and query-param builder.
 */
export function useAdminListPage(initialFilters = {}, initialPageSize = 10) {
  const filters = reactive({ ...initialFilters })
  const appliedFilters = reactive({ ...initialFilters })
  const currentPage = ref(1)
  const pageSize = ref(initialPageSize)
  const total = ref(0)
  const totalPages = ref(1)
  const loading = ref(false)
  const loadError = ref('')
  let requestSeq = 0

  function nextRequestSeq() {
    requestSeq += 1
    return requestSeq
  }

  function isLatestSeq(seq) {
    return seq === requestSeq
  }

  function beginListRequest() {
    return {
      seq: nextRequestSeq(),
      sessionGen: getSessionGeneration(),
      authzEpoch: authorizationEpoch.value,
    }
  }

  function isListRequestCurrent(guard) {
    if (!guard) return false
    return (
      guard.seq === requestSeq &&
      guard.sessionGen === getSessionGeneration() &&
      guard.authzEpoch === authorizationEpoch.value
    )
  }

  function applyFilters() {
    Object.keys(appliedFilters).forEach((key) => {
      appliedFilters[key] = filters[key]
    })
    currentPage.value = 1
  }

  function resetFilters() {
    Object.keys(initialFilters).forEach((key) => {
      filters[key] = initialFilters[key]
      appliedFilters[key] = initialFilters[key]
    })
    currentPage.value = 1
  }

  function buildQueryParams(extra = {}) {
    const params = {
      page: currentPage.value,
      pageSize: pageSize.value,
      ...extra,
    }
    Object.entries(appliedFilters).forEach(([key, val]) => {
      if (val !== '' && val !== null && val !== undefined) {
        params[key] = val
      }
    })
    return params
  }

  return {
    filters,
    appliedFilters,
    currentPage,
    pageSize,
    total,
    totalPages,
    loading,
    loadError,
    nextRequestSeq,
    isLatestSeq,
    beginListRequest,
    isListRequestCurrent,
    applyFilters,
    resetFilters,
    buildQueryParams,
  }
}
