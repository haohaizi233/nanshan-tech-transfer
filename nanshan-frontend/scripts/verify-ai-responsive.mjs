/**
 * P10-R2 Batch F：真实浏览器响应式验证（6 分辨率 + 125% 缩放）。
 * 检查：横向溢出、关键按钮可见、Tab 可达、Drawer 不超视口。
 * 用法：node scripts/verify-ai-responsive.mjs
 * 前置：npx vite preview --port 4173
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { chromium } from '@playwright/test'

const BASE = process.env.SHOT_BASE_URL || 'http://localhost:4173'
const OUT = '../docs/engineering/phase-p10-r2/responsive'
const prefix = '/api/tech-transfer/v1'
const runtime = '/admin/ai/runtime'
mkdirSync(OUT, { recursive: true })

async function seed(page) {
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-responsive-fixture'))
  await page.route(`**${prefix}/**`, async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.slice(prefix.length)
    const reply = (data) => route.fulfill({ status: 200, json: { code: 0, data } })
    const config = {
      enabled: true, revision: 1, activeVersion: 1,
      draft: {
        providers: [{ id: 'p1', name: '企业模型网关', url: 'https://model.example.com/v1', boundary: 'internal', adapter: 'openai', enabled: true }],
        models: [
          { id: 'm1', name: '主模型', provider_id: 'p1', upstream_id: 'model-primary', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: ['c1'], parameters: {} },
          { id: 'm2', name: '备用模型', provider_id: 'p1', upstream_id: 'model-backup', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: [], parameters: {} },
        ], routes: [],
      },
      verified: {}, embedding: { model: 'hash', dimensions: 64 },
      scenes: [{ code: 'graph_analysis', label: '知识图谱分析', capabilities: ['text'], internalOnly: true }],
    }
    if (path === '/admin/me/permissions') return reply({ userId: 1, userNo: 'RESP', displayName: '响应式测试', roleCode: 'super_admin', isPlatformAdmin: true, permissions: ['*'], authorizationVersion: 1, dataScope: 'all' })
    if (path === runtime + '/config') return reply({ ...config, activeConfiguration: { version: 1, contentHash: 'x', providers: config.draft.providers, models: config.draft.models, routes: [] }, expectedRoles: [] })
    if (path === runtime + '/credentials') return reply([{ id: 'c1', provider_id: 'p1' }])
    if (path === runtime + '/health/realtime') return reply({ models: [] })
    if (path === runtime + '/versions') return reply([])
    if (path === runtime + '/instances') return reply([])
    if (path === runtime + '/events') return reply([])
    if (path === runtime + '/usage') return reply({ models: [] })
    return reply({})
  })
}

const viewports = [
  { width: 1920, height: 1080, name: '1920x1080' },
  { width: 1600, height: 900, name: '1600x900' },
  { width: 1440, height: 900, name: '1440x900' },
  { width: 1366, height: 768, name: '1366x768' },
  { width: 1280, height: 800, name: '1280x800' },
  { width: 1024, height: 768, name: '1024x768' },
]

const results = []
const browser = await chromium.launch()
try {
  for (const vp of viewports) {
    const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: vp.name.includes('125') ? 1.25 : 1 })
    await seed(page)
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await page.waitForTimeout(500)
    const check = await page.evaluate(() => {
      const doc = document.documentElement
      const tabs = [...document.querySelectorAll('.ai-management__tab')]
      const addBtn = [...document.querySelectorAll('.aim-btn--primary')].find((el) => el.textContent.includes('添加模型'))
      return {
        overflowX: doc.scrollWidth > doc.clientWidth,
        scrollWidth: doc.scrollWidth, clientWidth: doc.clientWidth,
        tabCount: tabs.length,
        tabsVisible: tabs.every((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 }),
        addBtnVisible: addBtn ? (() => { const r = addBtn.getBoundingClientRect(); return r.right <= window.innerWidth && r.left >= 0 })() : null,
        tableOverflow: (() => { const el = document.querySelector('.ai-table-wrap'); return el ? el.scrollWidth > el.clientWidth : null })(),
      }
    })
    // Drawer 不超视口
    await page.getByRole('button', { name: '添加模型' }).click()
    await page.waitForTimeout(200)
    const drawer = await page.evaluate(() => {
      const el = document.querySelector('.ai-drawer')
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { withinViewport: r.left >= 0 && r.right <= window.innerWidth + 1 && r.top >= 0 && r.bottom <= window.innerHeight + 1, width: Math.round(r.width) }
    })
    results.push({ viewport: vp.name, ...check, drawer })
    await page.close()
  }
  // 125% 缩放（通过 CSS zoom 模拟，等价于浏览器缩放对布局的影响）
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  await seed(page)
  await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
  await page.evaluate(() => { document.body.style.zoom = '1.25' })
  await page.waitForTimeout(300)
  results.push({
    viewport: '1440x900@125%',
    overflowX: await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth),
    note: 'CSS zoom 1.25 模拟浏览器缩放',
  })
  await page.close()
} finally {
  await browser.close()
}
writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 2))
console.log(JSON.stringify(results, null, 2))
