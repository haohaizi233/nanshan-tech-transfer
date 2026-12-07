import test from 'node:test'
import assert from 'node:assert/strict'
import { createMemoryHistory, createRouter, isNavigationFailure } from 'vue-router'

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

  // Unqualified commit/cancel while a newer transaction is pending must be ignored
  const navC = beginNavigation('/admin/users', { source: 'sidebar' })
  assert.equal(commitNavigation('/admin/requirements'), false)
  assert.equal(cancelNavigation(undefined, 'late'), false)
  assert.equal(adminNavigationState.value.navigationStatus, 'pending')
  assert.equal(adminNavigationState.value.navigationId, navC)
  assert.equal(commitNavigation('/admin/users', navC), true)
})

test('P9-R2: real Vue Router concurrent async navigation keeps explicit navId transactions isolated', async () => {
  resetNavigation('/admin/overview')

  let resolveChunkA
  let rejectChunkFail
  const routeNavIds = new WeakMap()

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/overview', component: { template: '<div/>' } },
      {
        path: '/admin/slow-a',
        component: () => new Promise((resolve) => { resolveChunkA = () => resolve({ template: '<div/>' }) }),
      },
      {
        path: '/admin/fast-b',
        component: async () => {
          await new Promise((r) => setTimeout(r, 15))
          return { template: '<div/>' }
        },
      },
      {
        path: '/admin/fail-a',
        component: () => new Promise((_, reject) => { rejectChunkFail = () => reject(new Error('chunk failed')) }),
      },
    ],
  })

  router.beforeEach((to) => {
    const navId = adoptOrBeginNavigation(to.path)
    routeNavIds.set(to, navId)
  })
  router.afterEach((to, _from, failure) => {
    const navId = routeNavIds.get(to)
    if (!failure) {
      commitNavigation(to.path, navId)
      return
    }
    if (isNavigationFailure(failure)) {
      cancelNavigation(navId, 'cancelled')
    }
  })
  router.onError((err, to) => {
    const navId = to ? routeNavIds.get(to) : undefined
    failNavigation(err.message, navId)
  })

  await router.push('/admin/overview')
  assert.equal(adminNavigationState.value.committedRoute, '/admin/overview')

  // 1. Start slow-a, immediately click fast-b while slow-a is loading
  beginNavigation('/admin/slow-a', { source: 'sidebar' })
  const pA = router.push('/admin/slow-a').catch((e) => e)
  await new Promise((r) => setTimeout(r, 5))
  beginNavigation('/admin/fast-b', { source: 'sidebar' })
  const pB = router.push('/admin/fast-b')
  await pB
  resolveChunkA()
  await pA

  assert.equal(router.currentRoute.value.path, '/admin/fast-b')
  assert.equal(adminNavigationState.value.committedRoute, '/admin/fast-b')
  assert.equal(adminNavigationState.value.navigationStatus, 'committed')

  // 2. Start fail-a, immediately click fast-b (or overview), then fail-a rejects -> must NOT clobber newer nav
  beginNavigation('/admin/fail-a', { source: 'sidebar' })
  const pFail = router.push('/admin/fail-a').catch((e) => e)
  await new Promise((r) => setTimeout(r, 5))
  beginNavigation('/admin/overview', { source: 'sidebar' })
  const pOv = router.push('/admin/overview')
  rejectChunkFail()
  await Promise.all([pFail, pOv])

  assert.equal(router.currentRoute.value.path, '/admin/overview')
  assert.equal(adminNavigationState.value.committedRoute, '/admin/overview')
  assert.equal(adminNavigationState.value.navigationStatus, 'committed')
})

test('P9-R3 P1-B: adoptOrBeginNavigation only adopts once and concurrent same-path navigations get distinct navIds', () => {
  const sidebarId1 = beginNavigation('/admin/achievements', { source: 'sidebar' })
  const adopted1 = adoptOrBeginNavigation('/admin/achievements')
  assert.equal(adopted1, sidebarId1, 'first beforeEach adopts sidebar-initiated pending navId')

  const concurrentSamePath = adoptOrBeginNavigation('/admin/achievements')
  assert.notEqual(concurrentSamePath, sidebarId1, 'second concurrent same-path navigation must get a new navId')

  // Stale navId failure must return false and never overwrite newer committed/pending nav
  assert.equal(failNavigation('ChunkLoadError: old', sidebarId1), false)
  assert.equal(adminNavigationState.value.navigationId, concurrentSamePath)
  assert.equal(adminNavigationState.value.navigationStatus, 'pending')

  assert.equal(commitNavigation('/admin/achievements', concurrentSamePath), true)
  assert.equal(failNavigation('ChunkLoadError: stale after commit', sidebarId1), false)
  assert.equal(adminNavigationState.value.navigationStatus, 'committed')
})
