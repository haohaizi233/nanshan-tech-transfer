import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { chromium } from '@playwright/test'
import { diffHeapSnapshots } from './heap-snapshot-reader.mjs'

const args = process.argv.slice(2)
const getArg = (flag, fallback) => {
  const idx = args.indexOf(flag)
  return idx >= 0 ? args[idx + 1] : fallback
}

const outMatrixPath = getArg('--output-matrix', '../docs/engineering/phase-p9-admin-perf-r4/evidence/r4-memory-discrepancy-matrix.json')
const outRetainerPath = getArg('--output-retainer', '../docs/engineering/phase-p9-admin-perf-r4/evidence/r4-heap-retainer-baseline.json')
const PORT = Number(getArg('--port', 4195))
const BASE_URL = `http://127.0.0.1:${PORT}`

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
      if (Date.now() - start > timeoutMs) return reject(new Error(`Timeout at ${url}`))
      setTimeout(check, 200)
    }
    check()
  })
}

async function takeRawHeapSnapshot(cdp) {
  const chunks = []
  const onChunk = (evt) => chunks.push(evt.chunk)
  cdp.on('HeapProfiler.addHeapSnapshotChunk', onChunk)
  await cdp.send('HeapProfiler.takeHeapSnapshot', { reportProgress: false })
  cdp.off('HeapProfiler.addHeapSnapshotChunk', onChunk)
  return chunks.join('')
}

async function sampleCheckpoints(page, cdp, usePerfMonitor) {
  await cdp.send('HeapProfiler.collectGarbage')
  await page.waitForTimeout(100)
  await cdp.send('HeapProfiler.collectGarbage')
  const domCounters = await cdp.send('Memory.getDOMCounters')
  const perfMetrics = await cdp.send('Performance.getMetrics')
  const perfMap = Object.fromEntries(perfMetrics.metrics.map((m) => [m.name, m.value]))
  const liveDom = await page.evaluate(() => document.querySelectorAll('*').length)
  const counters = usePerfMonitor
    ? await page.evaluate(() => window.__NANSHAN_PERF__?.getSnapshot?.().counters || {})
    : {}
  return {
    jsHeapUsedMB: Number(((perfMap.JSHeapUsedSize || 0) / 1048576).toFixed(2)),
    cdpNodes: domCounters.nodes,
    cdpJsEventListeners: domCounters.jsEventListeners,
    cdpDocuments: domCounters.documents,
    liveDomNodes: liveDom,
    activeGraphInstances: counters.activeGraphInstances ?? 0,
    pendingGraphRafs: counters.pendingGraphRafs ?? 0,
  }
}

async function runExperiment(browser, exp) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  await context.addInitScript(() => {
    localStorage.setItem('nanshan_admin_token', 'r4-matrix-token')
    localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 1, userNo: 'A001', roleCode: 'super_admin' }))
    localStorage.setItem('nanshan_admin_login_session_id', 'ls_r4_matrix')
    localStorage.setItem('nanshan_admin_cred_rev', '1')
  })

  await context.route('**/api/tech-transfer/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const apiPath = url.pathname.replace('/api/tech-transfer/v1', '')
    const ok = (data) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 0, message: 'ok', data }) })

    if (apiPath === '/admin/me/permissions') {
      return ok({
        userId: 1,
        userNo: 'A001',
        roleCode: 'super_admin',
        dataScope: 'all',
        organizationIds: [],
        isSuperAdmin: true,
        isPlatformAdmin: true,
        authorizationVersion: 1,
        permissions: ['*'],
        scopes: [],
      })
    }
    if (apiPath === '/admin/notifications/summary') return ok({ total: 0, categories: {}, reviewBreakdown: {} })
    if (apiPath === '/admin/dashboard/summary') return ok({ users: 10, achievements: 10, demands: 10, cooperations: 5, institutions: 5 })
    if (apiPath === '/admin/dashboard/trend') return ok({ days: 7, labels: [], dates: [], users: [], achievements: [], demands: [] })
    if (apiPath === '/admin/achievements') {
      if (!exp.table) return ok({ list: [], total: 0, page: 1, pageSize: 10, totalPages: 1 })
      const list = Array.from({ length: 10 }, (_, i) => ({
        id: i + 1,
        title: `成果-${i + 1}`,
        orgName: '南山研究院',
        categoryName: '智能制造',
        status: 'published',
        maturityLevel: 'mature',
        cooperationType: 'transfer',
        version: 1,
        createdAt: '2026-12-01T10:00:00Z',
        updatedAt: '2026-12-06T10:00:00Z',
      }))
      return ok({ list, total: 10, page: 1, pageSize: 10, totalPages: 1 })
    }
    if (apiPath === '/admin/knowledge-graph/stats') return ok({ totalNodes: 24, totalEdges: 23, nodeCounts: {} })
    if (apiPath === '/admin/knowledge-graph/entities/search') {
      return ok({ list: [{ entityType: 'achievement', entityId: 1, label: '示例成果', status: 'published' }] })
    }
    if (apiPath === '/admin/knowledge-graph/subgraph') {
      const types = ['achievement', 'demand', 'institution', 'technology']
      const nodes = Array.from({ length: 24 }, (_, i) => ({
        id: `${types[i % types.length]}:${i + 1}`,
        entityType: types[i % types.length],
        entityId: i + 1,
        label: `节点-${i + 1}`,
        hop: i === 0 ? 0 : (i % 3) + 1,
        pagerank: 1 / (i + 1),
      }))
      const edges = Array.from({ length: 23 }, (_, i) => {
        const src = nodes[i % 24]
        const dst = nodes[(i * 7 + 3) % 24]
        return {
          id: `e:${i + 1}`,
          source: src.id,
          target: dst.id === src.id ? nodes[(i + 1) % 24].id : dst.id,
          relationType: 'matched_with',
          relationLabel: '匹配',
          relationSource: 'confirmed_fact',
          confidence: 0.9,
          reviewStatus: 'approved',
        }
      })
      return ok({ root: nodes[0].id, nodes, edges })
    }
    if (apiPath.startsWith('/admin/knowledge-graph/entities/')) {
      return ok({ entityType: 'achievement', entityId: 1, label: '示例成果', attributes: {} })
    }
    return ok({ list: [], items: [], total: 0 })
  })

  const page = await context.newPage()
  const cdp = await context.newCDPSession(page)
  await cdp.send('Performance.enable')
  await cdp.send('HeapProfiler.enable')

  const suffix = exp.perfMonitor ? '?perf=1' : ''
  await page.goto(`${BASE_URL}/admin/achievements${suffix}`, { waitUntil: 'networkidle' })
  if (exp.table) await page.locator('table tbody tr').first().waitFor({ state: 'visible', timeout: 10000 })

  const cycleOnce = async () => {
    if (exp.kg) {
      await page.locator('.sidebar .menu-item', { hasText: '科技知识图谱' }).click()
      await page.waitForURL(/\/admin\/knowledge-graph/, { timeout: 15000 })
      await page.locator('.kg-g6-container canvas').first().waitFor({ state: 'visible', timeout: 15000 })
      await page.waitForTimeout(200)
      if (exp.zoomClicks > 0) {
        for (let z = 0; z < exp.zoomClicks; z += 1) {
          await page.locator('.kg-zoom-dock button[title="放大"]').click()
        }
      }
    } else {
      await page.locator('.sidebar .menu-item', { hasText: '数据概览' }).click()
      await page.waitForURL(/\/admin\/overview/, { timeout: 15000 })
      await page.locator('h1:has-text("数据概览")').first().waitFor({ state: 'visible', timeout: 15000 })
    }
    await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
    await page.waitForURL(/\/admin\/achievements/, { timeout: 15000 })
    await page.locator('h1:has-text("成果管理")').first().waitFor({ state: 'visible', timeout: 15000 })
  }

  // Warmup 1 cycle
  await cycleOnce()

  const targets = [0, 1, 5, 10]
  const checkpoints = []
  let completed = 0
  let snap0 = null
  let snap10 = null

  for (const target of targets) {
    while (completed < target) {
      await cycleOnce()
      completed += 1
    }
    const cp = await sampleCheckpoints(page, cdp, exp.perfMonitor)
    checkpoints.push({ cycles: target, ...cp })
    if (exp.captureRetainer) {
      if (target === 0) snap0 = await takeRawHeapSnapshot(cdp)
      if (target === 10) snap10 = await takeRawHeapSnapshot(cdp)
    }
  }

  const delta10 = {
    nodesPerCycle: Number(((checkpoints[3].cdpNodes - checkpoints[0].cdpNodes) / 10).toFixed(2)),
    listenersPerCycle: Number(((checkpoints[3].cdpJsEventListeners - checkpoints[0].cdpJsEventListeners) / 10).toFixed(2)),
    heapDeltaMB: Number((checkpoints[3].jsHeapUsedMB - checkpoints[0].jsHeapUsedMB).toFixed(2)),
  }

  await context.close()
  return {
    name: exp.name,
    config: exp,
    checkpoints,
    delta10,
    retainerDiff: snap0 && snap10 ? diffHeapSnapshots(snap0, snap10) : null,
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
    const experiments = [
      { name: 'A_no_kg_no_table_no_perf', kg: false, table: false, perfMonitor: false, zoomClicks: 0 },
      { name: 'B_kg_no_table_no_perf', kg: true, table: false, perfMonitor: false, zoomClicks: 0 },
      { name: 'C_kg_table_no_perf', kg: true, table: true, perfMonitor: false, zoomClicks: 0 },
      { name: 'D_kg_table_perf_no_zoom', kg: true, table: true, perfMonitor: true, zoomClicks: 0 },
      { name: 'E_kg_table_perf_1_zoom', kg: true, table: true, perfMonitor: true, zoomClicks: 1, captureRetainer: true },
      { name: 'F_kg_table_perf_2_zoom', kg: true, table: true, perfMonitor: true, zoomClicks: 2 },
      { name: 'G_no_kg_table_perf', kg: false, table: true, perfMonitor: true, zoomClicks: 0 },
    ]

    const matrixResults = []
    let retainerReport = null
    for (const exp of experiments) {
      const res = await runExperiment(browser, exp)
      if (res.retainerDiff) {
        retainerReport = {
          generatedAt: new Date().toISOString(),
          experiment: exp.name,
          ...res.retainerDiff,
        }
      }
      matrixResults.push({
        name: res.name,
        config: res.config,
        checkpoints: res.checkpoints,
        delta10: res.delta10,
      })
    }

    const matrixOutput = {
      generatedAt: new Date().toISOString(),
      experiments: matrixResults,
    }
    fs.mkdirSync(path.dirname(outMatrixPath), { recursive: true })
    fs.writeFileSync(outMatrixPath, JSON.stringify(matrixOutput, null, 2))
    if (retainerReport) {
      fs.mkdirSync(path.dirname(outRetainerPath), { recursive: true })
      fs.writeFileSync(outRetainerPath, JSON.stringify(retainerReport, null, 2))
    }
    console.log(JSON.stringify(matrixOutput, null, 2))
    await browser.close()
  } finally {
    preview.kill()
  }
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
