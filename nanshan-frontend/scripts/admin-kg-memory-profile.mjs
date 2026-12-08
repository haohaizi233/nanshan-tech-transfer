import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { chromium } from '@playwright/test'

const args = process.argv.slice(2)
const getArg = (flag, fallback) => {
  const idx = args.indexOf(flag)
  return idx >= 0 ? args[idx + 1] : fallback
}

const outputPath = getArg('--output', null)
const cyclesArg = getArg('--cycles', '0,1,5,10')
const checkpointsTargets = cyclesArg
  .split(',')
  .map((s) => Number(s.trim()))
  .filter((n) => Number.isFinite(n) && n >= 0)
  .sort((a, b) => a - b)
const withHeapSnapshot = args.includes('--heap-snapshot')
const profileMode = getArg('--mode', 'kg') // 'kg' | 'overview'
const PORT = Number(getArg('--port', 4192))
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

async function takeV8SnapshotSummary(cdp) {
  const chunks = []
  const onChunk = (evt) => chunks.push(evt.chunk)
  cdp.on('HeapProfiler.addHeapSnapshotChunk', onChunk)
  await cdp.send('HeapProfiler.takeHeapSnapshot', { reportProgress: false })
  cdp.off('HeapProfiler.addHeapSnapshotChunk', onChunk)
  const raw = JSON.parse(chunks.join(''))
  const meta = raw.snapshot.meta
  const nodeFields = meta.node_fields
  const nodeFieldCount = nodeFields.length
  const typeIdx = nodeFields.indexOf('type')
  const nameIdx = nodeFields.indexOf('name')
  const selfSizeIdx = nodeFields.indexOf('self_size')
  const nodeTypes = meta.node_types[typeIdx] || []
  const strings = raw.strings
  const nodes = raw.nodes

  const countsByName = new Map()
  const sizeByName = new Map()
  let detachedDomCount = 0
  let detachedDomSize = 0
  let totalObjects = 0

  for (let i = 0; i < nodes.length; i += nodeFieldCount) {
    totalObjects += 1
    const typeName = nodeTypes[nodes[i + typeIdx]] || 'unknown'
    const name = strings[nodes[i + nameIdx]] || ''
    const selfSize = nodes[i + selfSizeIdx] || 0
    if (name.startsWith('Detached ')) {
      detachedDomCount += 1
      detachedDomSize += selfSize
    }
    if (
      typeName === 'object' ||
      typeName === 'native' ||
      name.startsWith('Detached ') ||
      name.startsWith('HTML') ||
      name.startsWith('SVG') ||
      name.includes('Graph') ||
      name.includes('Observer') ||
      name.includes('Canvas')
    ) {
      countsByName.set(name, (countsByName.get(name) || 0) + 1)
      sizeByName.set(name, (sizeByName.get(name) || 0) + selfSize)
    }
  }

  const topByCount = [...countsByName.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 25)
    .map(([name, count]) => ({ name, count, selfBytes: sizeByName.get(name) || 0 }))

  return {
    totalObjects,
    detachedDomCount,
    detachedDomSize,
    topByCount,
  }
}

async function collectCheckpoint(page, cdp, cycles, captureSnapshot = false) {
  await cdp.send('HeapProfiler.collectGarbage')
  await page.waitForTimeout(100)
  await cdp.send('HeapProfiler.collectGarbage')

  const domCounters = await cdp.send('Memory.getDOMCounters')
  const perfMetricsRaw = await cdp.send('Performance.getMetrics')
  const perfMap = Object.fromEntries(perfMetricsRaw.metrics.map((m) => [m.name, m.value]))

  const domBreakdown = await page.evaluate(() => {
    const all = Array.from(document.querySelectorAll('*'))
    const byTag = {}
    const bodyChildren = []
    for (const el of all) {
      const tag = el.tagName.toLowerCase()
      byTag[tag] = (byTag[tag] || 0) + 1
    }
    for (const child of document.body.children) {
      const cls = String(child.className || '').trim().split(/\s+/).filter(Boolean).slice(0, 3).join('.')
      bodyChildren.push({
        tag: child.tagName.toLowerCase(),
        cls,
        id: child.id || '',
        descendants: child.querySelectorAll('*').length + 1,
      })
    }
    const poppers = document.querySelectorAll('.el-popper').length
    const g6Nodes = document.querySelectorAll('[class*="g6-"], [class*="g-"]').length
    const svgs = document.querySelectorAll('svg').length
    const canvases = document.querySelectorAll('canvas').length
    return {
      liveDomTotal: all.length,
      poppers,
      g6Nodes,
      svgs,
      canvases,
      topTags: Object.entries(byTag).sort((a, b) => b[1] - a[1]).slice(0, 12),
      bodyChildrenCount: document.body.children.length,
      bodyChildrenSummary: bodyChildren.slice(0, 20),
    }
  })

  const perfCounters = await page.evaluate(() => window.__NANSHAN_PERF__?.getSnapshot?.().counters || {})

  const result = {
    cycles,
    jsHeapUsedMB: Number(((perfMap.JSHeapUsedSize || 0) / (1024 * 1024)).toFixed(2)),
    cdpNodes: domCounters.nodes,
    cdpDocuments: domCounters.documents,
    cdpJsEventListeners: domCounters.jsEventListeners,
    activeGraphInstances: perfCounters.activeGraphInstances ?? 0,
    pendingGraphRafs: perfCounters.pendingGraphRafs ?? 0,
    domBreakdown,
  }

  if (captureSnapshot) {
    result.heapSnapshot = await takeV8SnapshotSummary(cdp)
  }

  return result
}

async function run() {
  const preview = spawn('node', ['./node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], {
    stdio: 'ignore',
    detached: false,
  })

  try {
    await waitForServer(BASE_URL)
    const browser = await chromium.launch({ headless: true })
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    page.on('pageerror', (e) => console.error('PAGEERROR:', e.message))
    const cdp = await context.newCDPSession(page)
    await cdp.send('Performance.enable')
    await cdp.send('HeapProfiler.enable')

    await page.route('**/api/tech-transfer/v1/**', async (route) => {
      const url = new URL(route.request().url())
      const apiPath = url.pathname.replace('/api/tech-transfer/v1', '')
      const ok = (data) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ code: 0, message: 'ok', data, requestId: 'kg-prof' }),
        })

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
      if (apiPath === '/admin/notifications/summary') {
        return ok({ total: 0, categories: {}, reviewBreakdown: {} })
      }
      if (apiPath === '/admin/knowledge-graph/stats') {
        return ok({ totalNodes: 100, totalEdges: 250, nodeCounts: { achievement: 50, requirement: 50 } })
      }
      if (apiPath === '/admin/knowledge-graph/entities/search') {
        return ok({
          list: [{ entityType: 'achievement', entityId: 1, label: '高精度工业视觉检测', status: 'published' }],
        })
      }
      if (apiPath === '/admin/knowledge-graph/subgraph') {
        const types = ['achievement', 'demand', 'institution', 'technology']
        const nodes = Array.from({ length: 24 }, (_, i) => {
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
        const edges = Array.from({ length: 23 }, (_, i) => {
          const src = nodes[i % 24]
          const dst = nodes[(i * 7 + 3) % 24]
          return {
            id: `edge:${i + 1}`,
            source: src.id,
            target: dst.id === src.id ? nodes[(i + 1) % 24].id : dst.id,
            relationType: i % 2 === 0 ? 'matched_with' : 'in_technology',
            relationLabel: '匹配关系',
            relationSource: 'confirmed_fact',
            confidence: 0.9,
            reviewStatus: 'approved',
          }
        })
        return ok({ root: nodes[0].id, nodes, edges })
      }
      if (apiPath.startsWith('/admin/knowledge-graph/entities/')) {
        return ok({ entityType: 'achievement', entityId: 1, label: '高精度工业视觉检测', attributes: {} })
      }
      if (apiPath === '/achievements/categories' || apiPath === '/admin/demand-categories' || apiPath === '/admin/content-organizations') {
        return ok({ list: [], items: [] })
      }
      if (apiPath === '/admin/achievements') {
        const list = Array.from({ length: 10 }, (_, i) => ({
          id: i + 1,
          title: `示例成果 #${i + 1}`,
          orgName: '深圳南山智能制造研究院',
          categoryName: '智能制造',
          status: i % 2 === 0 ? 'published' : 'pending_review',
          maturityLevel: 'mature',
          cooperationType: 'transfer',
          version: 1,
          createdAt: '2026-12-01T10:00:00Z',
          updatedAt: '2026-12-06T10:00:00Z',
        }))
        return ok({ list, total: 25, page: 1, pageSize: 10, totalPages: 3 })
      }
      return ok({ list: [], items: [], total: 0 })
    })

    await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' })
    await page.evaluate(() => {
      const user = { id: 1, userNo: 'A001', roleCode: 'super_admin', name: 'Prof' }
      localStorage.setItem('nanshan_admin_token', 'prof-token')
      localStorage.setItem('nanshan_admin_refresh_token', 'prof-refresh')
      localStorage.setItem('nanshan_admin_user', JSON.stringify(user))
      localStorage.setItem('nanshan_admin_login_session_id', 'ls_prof')
      localStorage.setItem('nanshan_admin_cred_rev', '1')
    })

    await page.goto(`${BASE_URL}/admin/achievements?perf=1`, { waitUntil: 'networkidle' })

    const enterAndExitKg = async () => {
      if (profileMode === 'overview') {
        await page.locator('.sidebar .menu-item', { hasText: '数据概览' }).click()
        await page.waitForURL(/\/admin\/overview/, { timeout: 15000 })
        await page.locator('h1:has-text("数据概览")').first().waitFor({ state: 'visible', timeout: 15000 })
        await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
        await page.waitForURL(/\/admin\/achievements/, { timeout: 15000 })
        await page.locator('h1:has-text("成果管理")').first().waitFor({ state: 'visible', timeout: 15000 })
        return
      }
      const prevRenders = await page.evaluate(() => window.__NANSHAN_PERF__?.getSnapshot?.().counters?.graphRenders || 0)
      await page.locator('.sidebar .menu-item', { hasText: '科技知识图谱' }).click()
      await page.waitForURL(/\/admin\/knowledge-graph/, { timeout: 15000 })
      await page.waitForFunction(
        (prev) => (window.__NANSHAN_PERF__?.getSnapshot?.().counters?.graphRenders || 0) > prev,
        prevRenders,
        { timeout: 30000 },
      )
      await page.locator('.kg-zoom-dock button[title="放大"]').click().catch(() => {})
      await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
      await page.waitForURL(/\/admin\/achievements/, { timeout: 15000 })
      await page.waitForSelector('h1:has-text("成果管理")', { timeout: 15000 })
    }

    // Warmup 1 cycle
    await enterAndExitKg()

    const checkpoints = []
    let completed = 0
    const maxTarget = checkpointsTargets[checkpointsTargets.length - 1] ?? 10
    for (const target of checkpointsTargets) {
      while (completed < target) {
        await enterAndExitKg()
        completed += 1
      }
      const captureSnap = withHeapSnapshot && (target === 0 || target === maxTarget)
      checkpoints.push(await collectCheckpoint(page, cdp, target, captureSnap))
    }

    const report = {
      generatedAt: new Date().toISOString(),
      checkpoints,
    }
    if (outputPath) {
      fs.mkdirSync(path.dirname(outputPath), { recursive: true })
      fs.writeFileSync(outputPath, JSON.stringify(report, null, 2))
    }
    console.log(JSON.stringify(report, null, 2))
    await browser.close()
  } finally {
    preview.kill()
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
