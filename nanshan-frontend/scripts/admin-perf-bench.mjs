import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { execSync, spawn } from 'node:child_process'
import { chromium } from '@playwright/test'
import { diffHeapSnapshots } from './profiling/heap-snapshot-reader.mjs'

function readCommitSha() {
  try {
    return execSync('git rev-parse --short HEAD', { encoding: 'utf8' }).trim()
  } catch {
    return 'unknown'
  }
}

const args = process.argv.slice(2)
const getArg = (flag, fallback) => {
  const idx = args.indexOf(flag)
  return idx >= 0 ? args[idx + 1] : fallback
}

const outputPath = getArg('--output', null)
const apiLatencyMs = Number(getArg('--latency', 0))
const cpuRate = Number(getArg('--cpu-rate', 1))
const iterations = Number(getArg('--iterations', 30))
const mode = getArg('--mode', 'bench') // 'bench' | 'kg-scale' | 'memory' | 'memory-kg'
const cyclesArg = getArg('--cycles', '0,10,30,60,100')
const withRetainerDiff = args.includes('--retainer-diff')
const PORT = Number(getArg('--port', 4173))
const BASE_URL = `http://127.0.0.1:${PORT}`

function percentile(values, p) {
  if (!values.length) return 0
  const sorted = [...values].sort((a, b) => a - b)
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.ceil((p / 100) * sorted.length) - 1))
  return Number(sorted[idx].toFixed(2))
}

function summarize(values) {
  if (!values.length) return { count: 0, p50: 0, p95: 0, max: 0, mean: 0 }
  const mean = values.reduce((a, b) => a + b, 0) / values.length
  return {
    count: values.length,
    p50: percentile(values, 50),
    p95: percentile(values, 95),
    max: Number(Math.max(...values).toFixed(2)),
    mean: Number(mean.toFixed(2)),
  }
}

function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now()
  return new Promise((resolve, reject) => {
    const check = async () => {
      try {
        const res = await fetch(url)
        if (res.ok) return resolve()
      } catch {
        // retry
      }
      if (Date.now() - start > timeoutMs) {
        return reject(new Error(`Preview server timeout at ${url}`))
      }
      setTimeout(check, 250)
    }
    check()
  })
}

const FAKE_PERMISSIONS = {
  userId: 1,
  userNo: 'A00001',
  username: 'perf_admin',
  roleCode: 'super_admin',
  dataScope: 'all',
  organizationIds: [],
  isSuperAdmin: true,
  isPlatformAdmin: true,
  authorizationVersion: 7,
  permissions: ['*'],
  scopes: [],
}

function makeRows(prefix, count = 10) {
  return Array.from({ length: count }, (_, i) => ({
    id: i + 1,
    userId: i + 1,
    userNo: `U2026${String(i + 1).padStart(4, '0')}`,
    displayName: `管理员${i + 1}`,
    title: `${prefix}高性能智能视觉与工业检测装备项目 #${i + 1}`,
    name: `${prefix}南山科技成果转化示例机构 #${i + 1}`,
    orgName: '深圳南山智能制造研究院',
    sourceOrgName: '深圳南山智能制造研究院',
    categoryName: '智能制造',
    kind: 'platform',
    platformTypeKey: 'poc',
    platformType: '概念验证中心',
    status: i % 2 === 0 ? 'published' : 'pending_review',
    maturityLevel: 'mature',
    cooperationType: 'transfer',
    budgetMinWan: 50,
    budgetMaxWan: 150,
    version: 1,
    createdAt: '2026-12-01T10:00:00Z',
    updatedAt: '2026-12-06T10:00:00Z',
  }))
}

function makeSyntheticSubgraph(nodeCount, edgeCount) {
  const types = ['achievement', 'demand', 'institution', 'technology', 'inventor']
  const nodes = Array.from({ length: nodeCount }, (_, i) => {
    const t = types[i % types.length]
    const idNum = i + 1
    return {
      id: `${t}:${idNum}`,
      entityType: t,
      entityId: idNum,
      label: `节点-${t}-${idNum}`,
      hop: i === 0 ? 0 : (i % 3) + 1,
      pagerank: 1 / (i + 1),
    }
  })
  const edges = Array.from({ length: edgeCount }, (_, i) => {
    const src = nodes[i % nodeCount]
    const dst = nodes[(i * 7 + 3) % nodeCount]
    return {
      id: `edge:${i + 1}`,
      source: src.id,
      target: dst.id === src.id ? nodes[(i + 1) % nodeCount].id : dst.id,
      relationType: i % 2 === 0 ? 'matched_with' : 'in_technology',
      relationLabel: '匹配关系',
      relationSource: 'confirmed_fact',
      confidence: 0.9,
      reviewStatus: 'approved',
    }
  })
  return { root: nodes[0]?.id || 'achievement:1', nodes, edges }
}

async function installMockApi(context, tracker) {
  let kgScale = { nodes: 24, edges: 23 }
  tracker.setKgScale = (nodes, edges) => {
    kgScale = { nodes, edges }
  }

  await context.route('**/api/tech-transfer/v1/**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const apiPath = url.pathname.replace('/api/tech-transfer/v1', '')
    tracker.totalCalls += 1
    tracker.byPath[apiPath] = (tracker.byPath[apiPath] || 0) + 1
    if (apiPath === '/admin/me/permissions') tracker.permissionCalls += 1

    if (apiLatencyMs > 0) {
      await new Promise((r) => setTimeout(r, apiLatencyMs))
    }

    const ok = (data) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, message: 'ok', data, requestId: 'perf-mock' }),
      })

    if (apiPath === '/admin/me/permissions') return ok(FAKE_PERMISSIONS)
    if (apiPath === '/admin/notifications/summary') {
      return ok({
        total: 3,
        categories: { achievement: 1, demand: 1, cooperation: 1, organization: 0, membership: 0 },
        reviewBreakdown: { achievement: 1, demand: 1 },
      })
    }
    if (apiPath === '/admin/dashboard/summary') {
      return ok({
        users: 120,
        achievements: 85,
        demands: 64,
        cooperations: 22,
        institutions: 18,
        pendingAchievements: 2,
        pendingDemands: 3,
        pendingCooperations: 1,
        pendingOrganizationApplications: 0,
        pendingOrganizationAdminApplications: 0,
        pendingMembershipApplications: 0,
        achievementStatus: { published: 60, pending_review: 25 },
        demandStatus: { published: 40, pending_review: 24 },
      })
    }
    if (apiPath === '/admin/dashboard/trend') {
      return ok({
        days: 7,
        labels: ['12-01', '12-02', '12-03', '12-04', '12-05', '12-06', '12-07'],
        dates: ['12-01', '12-02', '12-03', '12-04', '12-05', '12-06', '12-07'],
        users: [1, 2, 3, 2, 4, 3, 5],
        achievements: [2, 1, 3, 2, 2, 4, 3],
        demands: [1, 3, 2, 1, 3, 2, 4],
      })
    }
    if (apiPath === '/admin/dashboard/todos' || apiPath === '/admin/dashboard/activities') {
      return ok({ list: [], total: 0 })
    }
    if (apiPath === '/achievements/categories') {
      return ok([
        { id: 1, code: 'smart_mfg', name: '智能制造', sortOrder: 1 },
        { id: 2, code: 'ai', name: '人工智能', sortOrder: 2 },
      ])
    }
    if (apiPath === '/admin/demand-categories') {
      return ok([
        { id: 1, code: 'tech_rd', name: '技术研发' },
        { id: 2, code: 'equip', name: '装备升级' },
      ])
    }
    if (apiPath === '/admin/content-organizations') {
      return ok([{ id: 1, name: '深圳南山智能制造研究院' }])
    }
    if (apiPath === '/admin/knowledge-graph/stats') {
      return ok({ approvedEdges: 42, pendingEdges: 3, publishedAchievements: 20, publishedDemands: 15 })
    }
    if (apiPath === '/admin/knowledge-graph/entities/search') {
      return ok({ list: [{ entityType: 'achievement', entityId: 1, label: '高精度工业视觉检测', status: 'published' }] })
    }
    if (apiPath === '/admin/knowledge-graph/subgraph') {
      return ok(makeSyntheticSubgraph(kgScale.nodes, kgScale.edges))
    }
    if (apiPath.startsWith('/admin/knowledge-graph/entities/')) {
      return ok({ entityType: 'achievement', entityId: 1, label: '高精度工业视觉检测', attributes: {} })
    }
    if (apiPath === '/admin/knowledge-graph/edges' || apiPath === '/admin/knowledge-graph/industry-intelligence') {
      return ok({ list: [], domains: [] })
    }
    let listVersion = 0
    if (
      apiPath === '/admin/achievements' ||
      apiPath === '/admin/demands' ||
      apiPath === '/admin/institutions' ||
      apiPath === '/admin/users' ||
      apiPath === '/admin/cooperations' ||
      apiPath === '/admin/logs' ||
      apiPath === '/admin/audit-logs' ||
      apiPath === '/admin/institution-registrations'
    ) {
      listVersion += 1
      const page = Number(url.searchParams.get('page') || 1)
      const pageSize = Number(url.searchParams.get('pageSize') || 10)
      return ok({ list: makeRows(`[v${listVersion}] `, Math.min(pageSize, 10)), total: 25, page, pageSize, totalPages: 3 })
    }
    if (apiPath === '/admin/ai/overview') {
      return ok({ runtime: { readiness: { aiChatReady: true }, chatWorkerCapacity: 2, executionSlotsAvailable: 2 } })
    }
    if (apiPath === '/admin/ai/funnel') {
      return ok({ stages: [], total: 0 })
    }
    if (apiPath === '/admin/ai/usage') {
      return ok({ dataStatus: 'ok', usageSource: 'provider_reported', chatTurns: 12, evaluationTasks: 3, totalTokens: 1000, reportedCalls: 5, totalCalls: 5 })
    }
    if (apiPath === '/admin/ai/recommendations') {
      return ok({ list: [], total: 0, page: 1, pageSize: 10, totalPages: 1 })
    }
    if (apiPath === '/admin/system/overview') {
      return ok({ platformStatus: 'healthy', services: [] })
    }
    if (apiPath === '/admin/system/roles' || apiPath === '/admin/system/administrators') {
      return ok({ list: [], roles: [], permissionGroups: [] })
    }

    tracker.unmatchedPaths.push(apiPath)
    return route.fulfill({
      status: 404,
      contentType: 'application/json',
      body: JSON.stringify({ code: 40400, message: `Unmocked API: ${apiPath}` }),
    })
  })
}

async function measureStep(page, cdp, tracker, fn) {
  const beforeTotal = tracker.totalCalls
  const beforePerm = tracker.permissionCalls
  const mBefore = await cdp.send('Performance.getMetrics')
  const mapBefore = Object.fromEntries(mBefore.metrics.map((m) => [m.name, m.value]))
  await page.evaluate(() => { window.__perfLongTasks = [] })

  const t0 = performance.now()
  const split = await fn(t0)
  const elapsed = Number((performance.now() - t0).toFixed(2))

  const mAfter = await cdp.send('Performance.getMetrics')
  const mapAfter = Object.fromEntries(mAfter.metrics.map((m) => [m.name, m.value]))
  const ltInfo = await page.evaluate(() => {
    const arr = window.__perfLongTasks || []
    return { count: arr.length, max: arr.length ? Number(Math.max(...arr).toFixed(2)) : 0 }
  })

  return {
    elapsed,
    split: split || {},
    permCalls: tracker.permissionCalls - beforePerm,
    totalCalls: tracker.totalCalls - beforeTotal,
    longTasks: ltInfo.count,
    maxBlockingMs: ltInfo.max,
    layoutCount: Math.max(0, (mapAfter.LayoutCount || 0) - (mapBefore.LayoutCount || 0)),
    layoutDurationMs: Number((((mapAfter.LayoutDuration || 0) - (mapBefore.LayoutDuration || 0)) * 1000).toFixed(2)),
    recalcStyleMs: Number((((mapAfter.RecalcStyleDuration || 0) - (mapBefore.RecalcStyleDuration || 0)) * 1000).toFixed(2)),
  }
}

async function runScenario(page, cdp, tracker, name, fn, count) {
  const durations = []
  const feedbackTimes = []
  const browserFeedbackTimes = []
  const commitTimes = []
  const shellReadyTimes = []
  const dataReadyTimes = []
  const permCalls = []
  const totalCalls = []
  const longTasks = []
  const maxBlocking = []
  const layoutCounts = []
  const layoutDurations = []
  const recalcDurations = []

  for (let i = 0; i < count; i += 1) {
    const r = await measureStep(page, cdp, tracker, (t0) => fn(i, t0))
    durations.push(r.elapsed)
    if (r.split.visualFeedbackMs != null) feedbackTimes.push(r.split.visualFeedbackMs)
    if (r.split.browserVisualFeedbackMs != null) browserFeedbackTimes.push(r.split.browserVisualFeedbackMs)
    if (r.split.routeCommitMs != null) commitTimes.push(r.split.routeCommitMs)
    if (r.split.shellReadyMs != null) shellReadyTimes.push(r.split.shellReadyMs)
    if (r.split.dataReadyMs != null) dataReadyTimes.push(r.split.dataReadyMs)
    permCalls.push(r.permCalls)
    totalCalls.push(r.totalCalls)
    longTasks.push(r.longTasks)
    maxBlocking.push(r.maxBlockingMs)
    layoutCounts.push(r.layoutCount)
    layoutDurations.push(r.layoutDurationMs)
    recalcDurations.push(r.recalcStyleMs)
  }

  return {
    scenario: name,
    sampleCount: count,
    durationMs: summarize(durations),
    visualFeedbackMs: summarize(feedbackTimes),
    browserVisualFeedbackMs: summarize(browserFeedbackTimes),
    routeCommitMs: summarize(commitTimes),
    shellReadyMs: summarize(shellReadyTimes),
    dataReadyMs: summarize(dataReadyTimes),
    rawSamples: {
      durations,
      visualFeedbackMs: feedbackTimes,
      browserVisualFeedbackMs: browserFeedbackTimes,
      dataReadyMs: dataReadyTimes,
    },
    permissionCalls: summarize(permCalls),
    totalApiCalls: summarize(totalCalls),
    longTasks: summarize(longTasks),
    maxBlockingMs: summarize(maxBlocking),
    layoutCount: summarize(layoutCounts),
    layoutDurationMs: summarize(layoutDurations),
    recalcStyleMs: summarize(recalcDurations),
  }
}

async function getHeapSnapshot(cdp) {
  const natural = await cdp.send('Performance.getMetrics')
  const natMap = Object.fromEntries(natural.metrics.map((m) => [m.name, m.value]))
  await cdp.send('HeapProfiler.enable').catch(() => {})
  await cdp.send('HeapProfiler.collectGarbage').catch(() => {})
  await new Promise((r) => setTimeout(r, 100))
  await cdp.send('HeapProfiler.collectGarbage').catch(() => {})
  const forced = await cdp.send('Performance.getMetrics')
  const forcedMap = Object.fromEntries(forced.metrics.map((m) => [m.name, m.value]))
  const domCounters = await cdp.send('Memory.getDOMCounters').catch(() => ({}))
  return {
    naturalHeapMB: Number(((natMap.JSHeapUsedSize || 0) / 1048576).toFixed(2)),
    forcedGcHeapMB: Number(((forcedMap.JSHeapUsedSize || 0) / 1048576).toFixed(2)),
    domNodes: domCounters.nodes || forcedMap.Nodes || natMap.Nodes || 0,
    jsEventListeners: domCounters.jsEventListeners || forcedMap.JSEventListeners || 0,
  }
}

async function main() {
  const preview = spawn('node', ['./node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], {
    stdio: 'ignore',
    detached: false,
  })

  try {
    await waitForServer(BASE_URL)
    const browser = await chromium.launch({ headless: true })
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const tracker = { totalCalls: 0, permissionCalls: 0, byPath: {}, unmatchedPaths: [] }
    await installMockApi(context, tracker)

    await context.addInitScript(() => {
      localStorage.setItem('nanshan_admin_token', 'perf-test-jwt-token')
      localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 1, username: 'perf_admin', roles: ['admin'] }))
      window.__perfLongTasks = []
      window.__perfPointerDownAt = 0
      window.__perfBrowserFeedbackMs = null
      window.addEventListener(
        'pointerdown',
        () => {
          const downAt = performance.now()
          window.__perfPointerDownAt = downAt
          window.__perfBrowserFeedbackMs = null
          requestAnimationFrame(() => {
            requestAnimationFrame(() => {
              if (window.__perfPointerDownAt === downAt) {
                window.__perfBrowserFeedbackMs = Number((performance.now() - downAt).toFixed(2))
              }
            })
          })
        },
        true
      )
      if (typeof PerformanceObserver !== 'undefined') {
        try {
          new PerformanceObserver((list) => {
            for (const entry of list.getEntries()) {
              window.__perfLongTasks.push(entry.duration)
            }
          }).observe({ type: 'longtask', buffered: true })
        } catch {
          // ignore
        }
      }
    })

    const page = await context.newPage()
    const consoleErrors = []
    const pageErrors = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })
    page.on('pageerror', (err) => {
      pageErrors.push(err?.message || String(err))
    })

    const cdp = await context.newCDPSession(page)
    await cdp.send('Performance.enable')
    if (cpuRate > 1) {
      await cdp.send('Emulation.setCPUThrottlingRate', { rate: cpuRate })
    }

    const coldT0 = performance.now()
    await page.goto(`${BASE_URL}/admin/overview?perf=1`, { waitUntil: 'domcontentloaded' })
    await page.locator('h1:has-text("数据概览")').first().waitFor({ state: 'visible', timeout: 15000 })
    const coldMs = Number((performance.now() - coldT0).toFixed(2))
    const initialSnap = await getHeapSnapshot(cdp)

    const clickNav = async (label, headingSelector, urlRegex, dataSelector, t0) => {
      const prevGraphRenders = await page.evaluate(() => window.__NANSHAN_PERF__?.getSnapshot?.().counters?.graphRenders || 0)
      const btn = page.locator('.sidebar .menu-item', { hasText: label })
      await btn.click()
      // 真实测量点击到视觉反馈（pending 或 active 类出现）
      await page.waitForFunction(
        (txt) => {
          const items = Array.from(document.querySelectorAll('.sidebar .menu-item'))
          const target = items.find((el) => el.textContent?.includes(txt))
          return Boolean(target && (target.classList.contains('pending') || target.classList.contains('active')))
        },
        label,
        { timeout: 5000 }
      )
      const visualFeedbackMs = Number((performance.now() - t0).toFixed(2))
      if (urlRegex) await page.waitForURL(urlRegex, { timeout: 15000 })
      const routeCommitMs = Number((performance.now() - t0).toFixed(2))
      await page.locator(headingSelector).first().waitFor({ state: 'visible', timeout: 15000 })
      const shellReadyMs = Number((performance.now() - t0).toFixed(2))
      if (dataSelector === '.kg-g6-container canvas') {
        await page.locator(dataSelector).first().waitFor({ state: 'visible', timeout: 15000 })
        await page.waitForFunction(
          (prev) => {
            const cur = window.__NANSHAN_PERF__?.getSnapshot?.().counters?.graphRenders || 0
            const c = document.querySelector('.kg-g6-container canvas')
            const rect = c?.getBoundingClientRect()
            return cur > prev && Boolean(rect && rect.width > 100 && rect.height > 100)
          },
          prevGraphRenders,
          { timeout: (cpuRate > 1 || mode === 'kg-scale') ? 90000 : 30000 }
        )
        await page.locator('.kg-zoom-dock button[title="放大"]').click()
      } else if (dataSelector) {
        await page.locator(dataSelector).first().waitFor({ state: 'visible', timeout: 15000 })
      }
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
      const dataReadyMs = Number((performance.now() - t0).toFixed(2))
      const browserVisualFeedbackMs = await page.evaluate(() => window.__perfBrowserFeedbackMs)
      return { visualFeedbackMs, browserVisualFeedbackMs, routeCommitMs, shellReadyMs, dataReadyMs }
    }

    let output = {}

    if (mode === 'kg-scale') {
      const scales = [
        [80, 200],
        [200, 500],
        [500, 1500],
        [1000, 3000],
      ]
      const kgResults = []
      for (const [nodes, edges] of scales) {
        tracker.setKgScale(nodes, edges)
        await clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, 'table tbody tr', performance.now())
        const t0 = performance.now()
        const split = await clickNav('科技知识图谱', 'h1:has-text("科技知识图谱")', /\/admin\/knowledge-graph/, '.kg-g6-container canvas', t0)
        const interactiveMs = Number((performance.now() - t0).toFixed(2))
        kgResults.push({ nodes, edges, ...split, interactiveMs })
      }
      output = { generatedAt: new Date().toISOString(), mode, config: { apiLatencyMs, cpuRate }, scales: kgResults }
    } else if (mode === 'memory-kg') {
      // 预热一次知识图谱后，按 0 / 10 / 30 / 60 / 100 次进入-交互-退出循环采样
      await clickNav('科技知识图谱', 'h1:has-text("科技知识图谱")', /\/admin\/knowledge-graph/, '.kg-g6-container canvas', performance.now())
      await clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, 'table tbody tr', performance.now())

      const checkpoints = []
      const targets = cyclesArg.split(',').map((s) => Number(s.trim())).filter((n) => Number.isFinite(n) && n >= 0)
      let completed = 0
      let snapFirst = null
      let snapLast = null
      const captureRaw = async () => {
        const chunks = []
        const onChunk = (evt) => chunks.push(evt.chunk)
        cdp.on('HeapProfiler.addHeapSnapshotChunk', onChunk)
        await cdp.send('HeapProfiler.takeHeapSnapshot', { reportProgress: false })
        cdp.off('HeapProfiler.addHeapSnapshotChunk', onChunk)
        return chunks.join('')
      }
      for (let ti = 0; ti < targets.length; ti += 1) {
        const target = targets[ti]
        while (completed < target) {
          await clickNav('科技知识图谱', 'h1:has-text("科技知识图谱")', /\/admin\/knowledge-graph/, '.kg-g6-container canvas', performance.now())
          await page.locator('.kg-zoom-dock button[title="放大"]').click()
          await clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, 'table tbody tr', performance.now())
          completed += 1
        }
        const snap = await getHeapSnapshot(cdp)
        const liveDomNodes = await page.evaluate(() => document.querySelectorAll('*').length)
        const perfCounters = await page.evaluate(() => window.__NANSHAN_PERF__?.getSnapshot?.().counters || {})
        checkpoints.push({
          cycles: target,
          ...snap,
          liveDomNodes,
          activeGraphInstances: perfCounters.activeGraphInstances ?? 0,
          pendingGraphRafs: perfCounters.pendingGraphRafs ?? 0,
        })
        if (withRetainerDiff && ti === 0) snapFirst = await captureRaw()
        if (withRetainerDiff && ti === targets.length - 1) snapLast = await captureRaw()
      }
      const retainerDiff = snapFirst && snapLast ? diffHeapSnapshots(snapFirst, snapLast) : undefined
      const appShellMounts = await page.evaluate(() => window.__NANSHAN_APP_SHELL_MOUNTS__ || 0)
      output = { generatedAt: new Date().toISOString(), mode, appShellMounts, consoleErrors, pageErrors, checkpoints, retainerDiff }
    } else if (mode === 'memory') {
      const checkpoints = []
      const cycleRoutes = [
        ['成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/],
        ['需求管理', 'h1:has-text("需求管理")', /\/admin\/requirements/],
        ['机构管理', 'h1:has-text("机构管理")', /\/admin\/institutions/],
        ['用户管理', 'h1:has-text("用户管理")', /\/admin\/users/],
      ]
      checkpoints.push({ stage: 'initial', ...(await getHeapSnapshot(cdp)) })
      for (let i = 0; i < 100; i += 1) {
        const [label, sel, re] = cycleRoutes[i % cycleRoutes.length]
        await clickNav(label, sel, re, null, performance.now())
      }
      checkpoints.push({ stage: 'after_100_nav', ...(await getHeapSnapshot(cdp)) })
      for (let i = 0; i < 200; i += 1) {
        const [label, sel, re] = cycleRoutes[i % cycleRoutes.length]
        await clickNav(label, sel, re, null, performance.now())
      }
      checkpoints.push({ stage: 'after_300_nav', ...(await getHeapSnapshot(cdp)) })
      for (let i = 0; i < 30; i += 1) {
        await clickNav('科技知识图谱', 'h1:has-text("科技知识图谱")', /\/admin\/knowledge-graph/, '.kg-g6-container canvas', performance.now())
        await clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, null, performance.now())
      }
      checkpoints.push({ stage: 'after_30_kg_cycles', ...(await getHeapSnapshot(cdp)) })
      for (let i = 0; i < 100; i += 1) {
        await page.locator('.sidebar .collapse-button').click()
      }
      await page.waitForTimeout(300)
      checkpoints.push({ stage: 'after_100_sidebar_toggles', ...(await getHeapSnapshot(cdp)) })
      output = { generatedAt: new Date().toISOString(), mode, checkpoints }
    } else {
      const results = []
      results.push(await runScenario(page, cdp, tracker, 'overview_to_achievements_and_back', async (i, t0) => {
        if (i % 2 === 0) return clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, 'table tbody tr', t0)
        return clickNav('数据概览', 'h1:has-text("数据概览")', /\/admin\/overview/, '.stat-card, .overview-page', t0)
      }, iterations))

      results.push(await runScenario(page, cdp, tracker, 'achievements_requirements_institutions_users', async (i, t0) => {
        const seq = [
          ['成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/],
          ['需求管理', 'h1:has-text("需求管理")', /\/admin\/requirements/],
          ['机构管理', 'h1:has-text("机构管理")', /\/admin\/institutions/],
          ['用户管理', 'h1:has-text("用户管理")', /\/admin\/users/],
        ]
        const [label, sel, re] = seq[i % seq.length]
        return clickNav(label, sel, re, 'table tbody tr', t0)
      }, iterations))

      results.push(await runScenario(page, cdp, tracker, 'ai_and_system_tabs', async (i, t0) => {
        if (i % 2 === 0) return clickNav('AI推荐管理', 'h1:has-text("AI 推荐管理")', /\/admin\/ai\//, null, t0)
        return clickNav('系统管理', 'h1:has-text("系统管理")', /\/admin\/system\//, null, t0)
      }, Math.min(iterations, 20)))

      results.push(await runScenario(page, cdp, tracker, 'knowledge_graph_enter_exit', async (i, t0) => {
        if (i % 2 === 0) return clickNav('科技知识图谱', 'h1:has-text("科技知识图谱")', /\/admin\/knowledge-graph/, '.kg-g6-container canvas', t0)
        return clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, 'table tbody tr', t0)
      }, Math.min(iterations, 20)))

      await clickNav('成果管理', 'h1:has-text("成果管理")', /\/admin\/achievements/, 'table tbody tr', performance.now())
      results.push(await runScenario(page, cdp, tracker, 'sidebar_toggle_on_table', async () => {
        await page.locator('.sidebar .collapse-button').click()
        await page.waitForTimeout(280)
        return {}
      }, Math.min(iterations, 20)))

      const finalSnap = await getHeapSnapshot(cdp)
      const runtimeMeta = await page.evaluate(() => ({
        appShellMounts: window.__NANSHAN_APP_SHELL_MOUNTS__ || 0,
        counters: window.__NANSHAN_PERF__?.getSnapshot?.().counters || {},
      }))
      output = {
        generatedAt: new Date().toISOString(),
        mode,
        config: { apiLatencyMs, cpuRate, iterations },
        coldLoadMs: coldMs,
        initialDomNodes: initialSnap.domNodes,
        finalDomNodes: finalSnap.domNodes,
        initialHeapMB: initialSnap.naturalHeapMB,
        finalHeapMB: finalSnap.naturalHeapMB,
        initialForcedGcHeapMB: initialSnap.forcedGcHeapMB,
        finalForcedGcHeapMB: finalSnap.forcedGcHeapMB,
        appShellMounts: runtimeMeta.appShellMounts,
        activeGraphInstances: runtimeMeta.counters.activeGraphInstances ?? 0,
        pendingGraphRafs: runtimeMeta.counters.pendingGraphRafs ?? 0,
        consoleErrors,
        pageErrors,
        apiCountsTotal: tracker.totalCalls,
        permissionCallsTotal: tracker.permissionCalls,
        unmatchedPaths: tracker.unmatchedPaths,
        scenarios: results,
      }
    }

    const envMeta = {
      commitSha: readCommitSha(),
      scriptVersion: 'p9-r4',
      browserVersion: browser.version(),
      operatingSystem: `${os.platform()} ${os.release()} (${os.arch()})`,
      cpuModel: os.cpus()?.[0]?.model || 'unknown',
      totalMemGB: Number((os.totalmem() / (1024 ** 3)).toFixed(2)),
      nodeVersion: process.version,
      viewport: { width: 1440, height: 900 },
      warmupIterations: 1,
      sampleCount: iterations,
    }
    output = { ...envMeta, ...output }
    const json = JSON.stringify(output, null, 2)
    if (outputPath) {
      fs.mkdirSync(path.dirname(outputPath), { recursive: true })
      fs.writeFileSync(outputPath, json, 'utf-8')
    }
    console.log(json)
    await browser.close()

    if (tracker.unmatchedPaths.length > 0) {
      throw new Error(`Unmocked API paths encountered: ${[...new Set(tracker.unmatchedPaths)].join(', ')}`)
    }
  } finally {
    preview.kill()
  }
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
