import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { chromium } from '@playwright/test'

const args = process.argv.slice(2)
const outArgIdx = args.indexOf('--output')
const outputPath = outArgIdx >= 0 ? args[outArgIdx + 1] : null
const latencyArgIdx = args.indexOf('--latency')
const apiLatencyMs = latencyArgIdx >= 0 ? Number(args[latencyArgIdx + 1] || 0) : 0
const cpuArgIdx = args.indexOf('--cpu-rate')
const cpuRate = cpuArgIdx >= 0 ? Number(args[cpuArgIdx + 1] || 1) : 1
const iterArgIdx = args.indexOf('--iterations')
const iterations = iterArgIdx >= 0 ? Number(args[iterArgIdx + 1] || 20) : 20

const portArgIdx = args.indexOf('--port')
const PORT = portArgIdx >= 0 ? Number(args[portArgIdx + 1] || 4173) : 4173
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
  username: 'perf_admin',
  roleCode: 'super_admin',
  isSuperAdmin: true,
  isPlatformAdmin: true,
  authorizationVersion: 7,
  permissions: ['*'],
  scopes: [],
}

const FAKE_ROWS = Array.from({ length: 15 }, (_, i) => ({
  id: i + 1,
  title: `高性能智能视觉与工业检测装备项目 #${i + 1}`,
  name: `南山科技成果转化示例条目 #${i + 1}`,
  username: `user_${i + 1}`,
  realName: `管理员${i + 1}`,
  orgName: '深圳南山智能制造研究院',
  sourceOrgName: '深圳南山智能制造研究院',
  categoryName: '智能制造',
  status: i % 2 === 0 ? 'published' : 'pending_review',
  maturityLevel: 'mature',
  cooperationType: 'transfer',
  createdAt: '2026-12-01T10:00:00Z',
  updatedAt: '2026-12-06T10:00:00Z',
}))

async function installMockApi(context, tracker) {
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
      return ok({ total: 3, categories: { achievement: 1, demand: 1, cooperation: 1, organization: 0, membership: 0 }, reviewBreakdown: { achievement: 1, demand: 1 } })
    }
    if (apiPath === '/admin/dashboard/summary') {
      return ok({ users: 120, achievements: 85, demands: 64, cooperations: 22, institutions: 18, pendingAchievements: 2, pendingDemands: 3, pendingCooperations: 1, pendingOrganizationApplications: 0, pendingOrganizationAdminApplications: 0, pendingMembershipApplications: 0, achievementStatus: {}, demandStatus: {} })
    }
    if (apiPath === '/admin/dashboard/trend') return ok({ days: 7, dates: ['12-01', '12-02', '12-03', '12-04', '12-05', '12-06', '12-07'], users: [1, 2, 3, 2, 4, 3, 5], achievements: [2, 1, 3, 2, 2, 4, 3], demands: [1, 3, 2, 1, 3, 2, 4] })
    if (apiPath === '/admin/dashboard/todos' || apiPath === '/admin/dashboard/activities') return ok({ list: [] })
    if (apiPath === '/admin/achievement-categories' || apiPath === '/admin/demand-categories' || apiPath === '/admin/content-organizations') {
      return ok([{ id: 1, name: '智能制造' }, { id: 2, name: '人工智能' }])
    }
    if (apiPath === '/admin/knowledge-graph/stats') {
      return ok({ approvedEdges: 42, pendingEdges: 3, publishedAchievements: 20, publishedDemands: 15 })
    }
    if (apiPath === '/admin/knowledge-graph/entities/search') {
      return ok({ list: [{ entityType: 'achievement', entityId: 1, label: '高精度工业视觉检测' }] })
    }
    if (apiPath === '/admin/knowledge-graph/subgraph') {
      return ok({
        root: 'achievement:1',
        nodes: Array.from({ length: 24 }, (_, i) => ({
          id: i === 0 ? 'achievement:1' : `demand:${i + 1}`,
          entityType: i === 0 ? 'achievement' : 'demand',
          entityId: i + 1,
          label: `节点-${i + 1}`,
          hop: i === 0 ? 0 : 1,
          pagerank: 0.1,
        })),
        edges: Array.from({ length: 23 }, (_, i) => ({
          id: `edge:${i + 1}`,
          source: 'achievement:1',
          target: `demand:${i + 2}`,
          relationType: 'matched_with',
          relationLabel: '匹配需求',
          relationSource: 'confirmed_fact',
          confidence: 1,
          reviewStatus: 'approved',
        })),
      })
    }
    if (apiPath === '/admin/knowledge-graph/edges' || apiPath === '/admin/knowledge-graph/industry-intelligence') {
      return ok({ list: [], domains: [] })
    }
    if (apiPath.startsWith('/admin/')) {
      return ok({ list: FAKE_ROWS, total: 15, page: 1, pageSize: 10, totalPages: 2 })
    }
    return ok({})
  })
}

async function runScenario(page, cdp, tracker, name, fn, count) {
  const durations = []
  const permCalls = []
  const totalCalls = []
  const longTasks = []
  const layoutCounts = []
  const layoutDurations = []
  const recalcDurations = []

  for (let i = 0; i < count; i += 1) {
    const beforeTotal = tracker.totalCalls
    const beforePerm = tracker.permissionCalls
    const mBefore = await cdp.send('Performance.getMetrics')
    const mapBefore = Object.fromEntries(mBefore.metrics.map((m) => [m.name, m.value]))
    await page.evaluate(() => { window.__perfLongTasks = [] })

    const t0 = performance.now()
    await fn(i)
    const elapsed = Number((performance.now() - t0).toFixed(2))

    const mAfter = await cdp.send('Performance.getMetrics')
    const mapAfter = Object.fromEntries(mAfter.metrics.map((m) => [m.name, m.value]))
    const lt = await page.evaluate(() => (window.__perfLongTasks || []).length)

    durations.push(elapsed)
    permCalls.push(tracker.permissionCalls - beforePerm)
    totalCalls.push(tracker.totalCalls - beforeTotal)
    longTasks.push(lt)
    layoutCounts.push(Math.max(0, (mapAfter.LayoutCount || 0) - (mapBefore.LayoutCount || 0)))
    layoutDurations.push(Number((((mapAfter.LayoutDuration || 0) - (mapBefore.LayoutDuration || 0)) * 1000).toFixed(2)))
    recalcDurations.push(Number((((mapAfter.RecalcStyleDuration || 0) - (mapBefore.RecalcStyleDuration || 0)) * 1000).toFixed(2)))
  }

  return {
    scenario: name,
    durationMs: summarize(durations),
    permissionCalls: summarize(permCalls),
    totalApiCalls: summarize(totalCalls),
    longTasks: summarize(longTasks),
    layoutCount: summarize(layoutCounts),
    layoutDurationMs: summarize(layoutDurations),
    recalcStyleMs: summarize(recalcDurations),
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
    const tracker = { totalCalls: 0, permissionCalls: 0, byPath: {} }
    await installMockApi(context, tracker)

    await context.addInitScript(() => {
      localStorage.setItem('nanshan_admin_token', 'perf-test-jwt-token')
      localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 1, username: 'perf_admin', roles: ['admin'] }))
      window.__perfLongTasks = []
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
    const cdp = await context.newCDPSession(page)
    await cdp.send('Performance.enable')
    if (cpuRate > 1) {
      await cdp.send('Emulation.setCPUThrottlingRate', { rate: cpuRate })
    }

    const coldT0 = performance.now()
    await page.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })
    const coldMs = Number((performance.now() - coldT0).toFixed(2))
    const initialMetrics = await cdp.send('Performance.getMetrics')
    const initialMap = Object.fromEntries(initialMetrics.metrics.map((m) => [m.name, m.value]))

    const clickNav = async (label, headingSelector) => {
      await page.locator('.sidebar .menu-item', { hasText: label }).click()
      await page.waitForSelector(headingSelector, { timeout: 10000 })
    }

    const results = []
    results.push(await runScenario(page, cdp, tracker, 'overview_to_achievements_and_back', async (i) => {
      if (i % 2 === 0) await clickNav('成果管理', 'h1:has-text("成果管理")')
      else await clickNav('数据概览', 'h1:has-text("数据概览")')
    }, iterations))

    results.push(await runScenario(page, cdp, tracker, 'achievements_requirements_institutions_users', async (i) => {
      const seq = [
        ['成果管理', 'h1:has-text("成果管理")'],
        ['需求管理', 'h1:has-text("需求管理")'],
        ['机构管理', 'h1:has-text("机构管理")'],
        ['用户管理', 'h1:has-text("用户管理")'],
      ]
      const [label, sel] = seq[i % seq.length]
      await clickNav(label, sel)
    }, iterations))

    results.push(await runScenario(page, cdp, tracker, 'ai_and_system_tabs', async (i) => {
      if (i % 2 === 0) {
        await clickNav('AI推荐管理', 'h1:has-text("AI 推荐管理")')
      } else {
        await clickNav('系统管理', 'h1:has-text("系统管理")')
      }
    }, Math.min(iterations, 10)))

    results.push(await runScenario(page, cdp, tracker, 'knowledge_graph_enter_exit', async (i) => {
      if (i % 2 === 0) await clickNav('科技知识图谱', 'h1:has-text("科技知识图谱")')
      else await clickNav('成果管理', 'h1:has-text("成果管理")')
    }, Math.min(iterations, 10)))

    await clickNav('成果管理', 'h1:has-text("成果管理")')
    results.push(await runScenario(page, cdp, tracker, 'sidebar_toggle_on_table', async () => {
      await page.locator('.sidebar .collapse-button').click()
      await page.waitForTimeout(260)
    }, iterations))

    const finalMetrics = await cdp.send('Performance.getMetrics')
    const finalMap = Object.fromEntries(finalMetrics.metrics.map((m) => [m.name, m.value]))

    const report = {
      generatedAt: new Date().toISOString(),
      config: { apiLatencyMs, cpuRate, iterations },
      coldLoadMs: coldMs,
      initialDomNodes: initialMap.Nodes || 0,
      finalDomNodes: finalMap.Nodes || 0,
      initialHeapMB: Number(((initialMap.JSHeapUsedSize || 0) / 1048576).toFixed(2)),
      finalHeapMB: Number(((finalMap.JSHeapUsedSize || 0) / 1048576).toFixed(2)),
      apiCountsTotal: tracker.totalCalls,
      permissionCallsTotal: tracker.permissionCalls,
      scenarios: results,
    }

    const json = JSON.stringify(report, null, 2)
    if (outputPath) {
      fs.mkdirSync(path.dirname(outputPath), { recursive: true })
      fs.writeFileSync(outputPath, json, 'utf-8')
    }
    console.log(json)
    await browser.close()
  } finally {
    preview.kill()
  }
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
