import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { useAdminListPage } from '../composables/useAdminListPage.js'

test('useAdminListPage manages filters, pagination, reset, and query params', () => {
  const state = useAdminListPage({ targetType: '', actorUserId: '' }, 20)
  state.filters.targetType = 'achievement'
  state.filters.actorUserId = '42'
  state.currentPage.value = 3

  // Before applyFilters, buildQueryParams uses appliedFilters (empty)
  assert.deepEqual(state.buildQueryParams(), { page: 3, pageSize: 20 })

  state.applyFilters()
  assert.equal(state.currentPage.value, 1)
  assert.deepEqual(state.buildQueryParams({ extra: '1' }), {
    page: 1,
    pageSize: 20,
    targetType: 'achievement',
    actorUserId: '42',
    extra: '1',
  })

  state.resetFilters()
  assert.equal(state.filters.targetType, '')
  assert.equal(state.appliedFilters.targetType, '')
  assert.equal(state.currentPage.value, 1)
})

test('LogView.vue wires useAdminListPage composable', () => {
  const src = readFileSync(new URL('../views/admin/LogView.vue', import.meta.url), 'utf8')
  assert.match(src, /useAdminListPage/)
})
