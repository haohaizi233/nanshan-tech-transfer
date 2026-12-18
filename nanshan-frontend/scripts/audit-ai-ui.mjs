/**
 * P10-R2 Phase 0：AI 服务管理表现层审计（真实构建页面 + Computed Style）。
 * 只读审计：采集按钮/卡片/状态徽标的计算样式、DOM 结构、布局留白，输出 JSON + 截图。
 * 用法：node scripts/audit-ai-ui.mjs [outDir]
 * 前置：npx vite preview --port 4173
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { chromium } from '@playwright/test'

const BASE = process.env.SHOT_BASE_URL || 'http://localhost:4173'
const OUT = process.argv[2] || '../docs/engineering/phase-p10-r2/audit'
const prefix = '/api/tech-transfer/v1'
const runtime = '/admin/ai/runtime'

const state = {
  enabled: true, revision: 3, activeVersion: 2,
  draft: {
    providers: [
      { id: 'enterprise', name: '企业模型网关', url: 'https://model.example.com/v1', boundary: 'internal', adapter: 'openai', enabled: true },
      { id: 'external', name: '外部云服务', url: 'https://api.example.org/v1/chat/completions', boundary: 'approved_external', adapter: 'openai', enabled: true },
    ],
    models: [
      { id: 'qwen-main', name: 'Qwen4-35B-A3B（自研）', provider_id: 'enterprise', upstream_id: 'Qwen3.5-35B-A3B-Q4_NVMe', kind: 'generation', enabled: true, capabilities: ['text', 'json', 'stream'], credential_ids: ['cred-1'], parameters: { temperature: 0.3 }, context_window: 32768, output_limit: 4096, verified: { fingerprint: 'x' } },
      { id: 'deepseek', name: 'DeepSeek V4.1 Flash', provider_id: 'external', upstream_id: 'deepseek-flash', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: ['cred-2'], parameters: {}, context_window: 65536, output_limit: 8192 },
      { id: 'mimo', name: '小米 MiMo v2.6 Flash', provider_id: 'external', upstream_id: 'mimo-v2.6', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: [], parameters: {}, context_window: 32768, output_limit: 4096 },
    ],
    routes: [],
  },
  verified: { 'qwen-main': { fingerprint: 'x', capabilities: ['text', 'json', 'stream'] } },
  embedding: { model: 'text-embedding-3', dimensions: 1024 },
  scenes: [{ code: 'graph_analysis', label: '知识图谱分析', description: '图谱实体与关系分析', capabilities: ['text', 'json'], internalOnly: true }],
}
const credentials = [{ id: 'cred-1', provider_id: 'enterprise' }, { id: 'cred-2', provider_id: 'external' }]
mkdirSync(OUT, { recursive: true })

const browser = await chromium.launch()
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } })
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-audit-fixture'))
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_permissions', JSON.stringify(['*'])))
  await page.route(`**${prefix}/**`, async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.slice(prefix.length)
    const payload = req.postDataJSON?.() || {}
    const reply = (data) => route.fulfill({ status: 200, json: { code: 0, data } })
    if (path === '/admin/me/permissions') return reply({ userId: 1, userNo: 'AUDIT', displayName: '审计管理员', roleCode: 'super_admin', isPlatformAdmin: true, permissions: ['*'], authorizationVersion: 1, dataScope: 'all' })
    if (path === runtime + '/config') return reply({ ...state, activeConfiguration: { version: 2, contentHash: 'audit', providers: state.draft.providers.slice(0, 1), models: state.draft.models.slice(0, 1), routes: [], summary: { providerCount: 1, modelCount: 1, routeCount: 0 } }, expectedRoles: ['api', 'chat-worker', 'eval-worker', 'ai-agent'] })
    if (path === runtime + '/credentials') return reply(credentials)
    if (path === runtime + '/health/realtime') return reply({ models: [], collectedAt: null })
    if (path === runtime + '/versions') return reply([])
    if (path === runtime + '/instances') return reply([])
    if (path === runtime + '/events') return reply([])
    if (path === runtime + '/usage') return reply({ models: [] })
    return reply({})
  })
  await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
  await page.waitForTimeout(1200)

  const report = await page.evaluate(() => {
    const cs = (el) => {
      if (!el) return null
      const s = getComputedStyle(el)
      const r = el.getBoundingClientRect()
      return {
        tag: el.tagName.toLowerCase(), cls: el.className?.toString?.().slice(0, 120),
        text: (el.textContent || '').trim().slice(0, 60),
        background: s.background, backgroundImage: s.backgroundImage, border: s.border,
        borderRadius: s.borderRadius, boxShadow: s.boxShadow, color: s.color,
        fontSize: s.fontSize, fontWeight: s.fontWeight, height: Math.round(r.height),
        width: Math.round(r.width), x: Math.round(r.x), y: Math.round(r.y),
        appearance: s.appearance, outline: s.outline,
      }
    }
    const buttons = [...document.querySelectorAll('.ai-management button')].slice(0, 15).map(cs)
    const chips = [...document.querySelectorAll('.ai-management .ai-status')].slice(0, 12).map(cs)
    const cards = [...document.querySelectorAll('.admin-content .ai-model-card, .admin-content .panel')].slice(0, 8).map(cs)
    const content = document.querySelector('.admin-content')
    const bodyOverflow = document.documentElement.scrollWidth > document.documentElement.clientWidth
    return {
      url: location.href,
      title: document.title,
      bodyOverflowX: bodyOverflow,
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      contentWidth: content ? Math.round(content.getBoundingClientRect().width) : null,
      buttons, chips, cards,
      chipCount: document.querySelectorAll('.ai-management .ai-status').length,
      buttonCount: document.querySelectorAll('.ai-management button').length,
      rootClass: document.querySelector('.ai-management')?.className ?? 'MISSING',
      allButtons: document.querySelectorAll('button').length,
      h2Texts: [...document.querySelectorAll('.admin-content h2')].map((el) => el.textContent?.trim()),
    }
  })
  // Batch B interaction checks
  const interaction = {}
  interaction.rowsBefore = await page.locator('.ai-table tbody tr').count()
  await page.getByRole('searchbox', { name: '搜索模型' }).fill('deepseek')
  await page.waitForTimeout(200)
  interaction.rowsAfterSearch = await page.locator('.ai-table tbody tr').count()
  await page.getByRole('searchbox', { name: '搜索模型' }).fill('')
  interaction.drawerBefore = await page.locator('.ai-drawer').count()
  await page.getByRole('button', { name: '添加模型' }).click()
  await page.waitForTimeout(300)
  interaction.drawerAfter = await page.locator('.ai-drawer').count()
  interaction.drawerTitle = await page.locator('.ai-drawer__head h2').textContent().catch(() => '')
  interaction.nativeButtonStyle = await page.locator('.ai-drawer button').first().evaluate(el => {
    const s = getComputedStyle(el); return { appearance: s.appearance, borderStyle: s.borderTopStyle, bg: s.backgroundImage }
  }).catch(() => null)
  await page.screenshot({ path: `${OUT}/after-batch-b-drawer-1920.png`, fullPage: true })
  await page.keyboard.press('Escape')
  await page.waitForTimeout(200)
  interaction.drawerAfterEsc = await page.locator('.ai-drawer').count()
  // Batch C: providers tab
  await page.getByRole('link', { name: '服务与密钥' }).click()
  await page.waitForTimeout(600)
  interaction.providersH2 = await page.locator('.ai-card__title').allTextContents()
  interaction.credentialLabels = await page.locator('.ai-table__num').allTextContents()
  interaction.secretLeak = await page.evaluate(() => document.body.innerText.includes('isolated-browser-fixture-key'))
  await page.screenshot({ path: `${OUT}/after-batch-c-providers-1920.png`, fullPage: true })
  // Batch D: policies tab
  await page.getByRole('link', { name: '业务策略' }).click()
  await page.waitForTimeout(500)
  interaction.policiesTitle = await page.locator('.ai-card__title').first().textContent()
  interaction.chainNodes = await page.locator('.routing-chain__node').count()
  interaction.chainNote = await page.locator('.ai-card__hint').filter({ hasText: '调用链表示' }).count()
  await page.screenshot({ path: `${OUT}/after-batch-d-policies-1920.png`, fullPage: true })
  // Batch E: releases tab
  await page.getByRole('link', { name: '发布记录' }).click()
  await page.waitForTimeout(500)
  interaction.releasesTitle = await page.locator('.ai-card__title').allTextContents()
  interaction.syncUnknown = await page.locator('.ai-card__hint').filter({ hasText: '无法确认实例' }).count()
  await page.screenshot({ path: `${OUT}/after-batch-e-releases-1920.png`, fullPage: true })
  console.log('INTERACTION ' + JSON.stringify(interaction))
  await page.screenshot({ path: `${OUT}/before-models-1920.png`, fullPage: true })
  writeFileSync(`${OUT}/computed-style.json`, JSON.stringify(report, null, 2))
  console.log(JSON.stringify({ chipCount: report.chipCount, buttonCount: report.buttonCount, bodyOverflowX: report.bodyOverflowX, h2Texts: report.h2Texts, sampleButton: report.buttons[0], sampleChip: report.chips[0] }, null, 2))
} finally {
  await browser.close()
}
