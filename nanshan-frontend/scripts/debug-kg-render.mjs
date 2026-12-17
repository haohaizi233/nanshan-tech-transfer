/** 调试：抓取知识图谱页控制台错误与 canvas 状态 */
import { chromium } from '@playwright/test'

const BASE = process.env.SHOT_BASE_URL || 'http://localhost:4173'
const API = '**/api/tech-transfer/v1/**'

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.on('console', (msg) => {
  if (['error', 'warning'].includes(msg.type())) console.log('[console]', msg.type(), msg.text().slice(0, 300))
})
page.on('pageerror', (err) => console.log('[pageerror]', String(err).slice(0, 500)))
page.on('requestfailed', (req) => console.log('[requestfailed]', req.url().slice(-120), req.failure()?.errorText))

await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-delivery-fixture'))

const nodes = Array.from({ length: 5 }, (_, i) => ({
  id: `achievement:${i + 1}`, entityType: 'achievement', entityId: i + 1,
  label: `测试成果${i + 1}`, hop: i === 0 ? 0 : 1, degree: 5, importance: 0.5, status: 'published',
}))
const edges = [
  { id: 'e1', source: 'achievement:1', target: 'achievement:2', relationType: 'related_to', relationLabel: '关联', relationSource: 'confirmed_fact' },
]

await page.route(API, async (route) => {
  const path = new URL(route.request().url()).pathname.slice('/api/tech-transfer/v1'.length)
  const reply = (data) => route.fulfill({ status: 200, json: { code: 0, data } })
  if (path === '/admin/me/permissions') return reply({ userId: 1, userNo: 'X', displayName: 'X', roleCode: 'super_admin', isPlatformAdmin: true, permissions: ['*'], authorizationVersion: 1, dataScope: 'all' })
  if (path === '/admin/knowledge-graph/stats') return reply({ approvedEdges: 1, pendingEdges: 0, publishedAchievements: 5, publishedDemands: 0 })
  if (path === '/admin/knowledge-graph/entities/search') return reply({ list: [{ entityType: 'achievement', entityId: 1, label: '测试成果1', status: 'published' }] })
  if (path === '/admin/knowledge-graph/subgraph') return reply({ root: 'achievement:1', nodes, edges })
  if (path.startsWith('/admin/knowledge-graph/entities/')) return reply({ neighborCounts: {}, sourceCounts: {} })
  return reply({})
})

await page.goto(`${BASE}/admin/knowledge-graph`)
await new Promise((r) => setTimeout(r, 4000))

const info = await page.evaluate(() => {
  const rect = (el) => {
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }
  }
  const canvases = [...document.querySelectorAll('canvas')].map((c) => ({
    w: c.width, h: c.height, cw: c.clientWidth, ch: c.clientHeight,
    visible: Boolean(c.offsetWidth || c.offsetHeight),
    parentClass: c.parentElement?.className || '',
    rect: rect(c),
  }))
  const shell = document.querySelector('.kg-canvas-shell')
  const holder = document.querySelector('.kg-minimap-holder')
  const holderStyle = holder ? (({ position, right, bottom, left, top, display, visibility, zIndex, width, height }) =>
    ({ position, right, bottom, left, top, display, visibility, zIndex, width, height }))(getComputedStyle(holder)) : null
  const minimapEls = [...document.querySelectorAll('[class*=minimap]')].map((el) => ({
    tag: el.tagName, className: String(el.className).slice(0, 120), rect: rect(el),
    childCount: el.childElementCount,
  }))
  return {
    canvasCount: canvases.length,
    canvases,
    shellClass: shell?.className,
    shellRect: rect(shell),
    holderRect: rect(holder),
    holderStyle,
    holderInlineStyle: holder?.getAttribute('style'),
    holderDataAttrs: holder ? [...holder.attributes].map((a) => `${a.name}=${String(a.value).slice(0, 60)}`) : [],
    holderChildren: holder ? [...holder.children].map((el) => ({
      tag: el.tagName,
      className: String(el.className).slice(0, 80),
      inlineStyle: el.getAttribute('style'),
      rect: rect(el),
    })) : [],
    minimapEls,
  }
})
console.log('STATE', JSON.stringify(info, null, 2))
await page.screenshot({ path: 'test-results/debug-kg-minimap.png', fullPage: true })
await browser.close()
