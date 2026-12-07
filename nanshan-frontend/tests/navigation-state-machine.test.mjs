import test from 'node:test'
import assert from 'node:assert/strict'

const {
  adminNavigationState,
  beginNavigation,
  adoptOrBeginNavigation,
  updateNavigationTarget,
  commitNavigation,
  cancelNavigation,
  failNavigation,
  resetNavigation,
} = await import('../src/utils/adminNavigation.js')

test('adoptOrBeginNavigation reuses pending interactive navId and redirects keep same id', () => {
  resetNavigation('/admin/overview')

  const clickId = beginNavigation('/admin/ai', { source: 'sidebar' })
  assert.equal(adminNavigationState.value.navigationStatus, 'pending')

  // router.beforeEach for /admin/ai adopts same ID
  const beforeEachId = adoptOrBeginNavigation('/admin/ai')
  assert.equal(beforeEachId, clickId)

  // Nested redirect /admin/ai -> /admin/ai/overview updates target under same ID
  updateNavigationTarget(beforeEachId, '/admin/ai/overview')
  assert.equal(adminNavigationState.value.pendingRoute, '/admin/ai/overview')
  assert.equal(adminNavigationState.value.navigationId, clickId)

  const committed = commitNavigation('/admin/ai/overview', beforeEachId)
  assert.equal(committed, true)
  assert.equal(adminNavigationState.value.navigationStatus, 'committed')
  assert.equal(adminNavigationState.value.committedRoute, '/admin/ai/overview')
  assert.equal(adminNavigationState.value.pendingRoute, '')
})

test('old navigation failure/cancellation/commit never clears newer navigation pending state', () => {
  resetNavigation('/admin/overview')

  const navA = beginNavigation('/admin/achievements', { source: 'sidebar' })
  const navB = beginNavigation('/admin/requirements', { source: 'sidebar' })
  assert.ok(navB > navA)

  // Old navA cancelled/failed/committed late -> must be ignored
  assert.equal(cancelNavigation(navA, 'aborted'), false)
  assert.equal(failNavigation('late error', navA), false)
  assert.equal(commitNavigation('/admin/achievements', navA), false)
  assert.equal(adminNavigationState.value.navigationStatus, 'pending')
  assert.equal(adminNavigationState.value.pendingRoute, '/admin/requirements')

  // New navB commits cleanly
  assert.equal(commitNavigation('/admin/requirements', navB), true)
  assert.equal(adminNavigationState.value.committedRoute, '/admin/requirements')
  assert.equal(adminNavigationState.value.navigationStatus, 'committed')
})
