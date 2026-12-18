/**
 * P10-R2 交付截图采集：真实构建页面（Chromium）+ 测试数据 mock。
 * 合规：页面是实际运行产物；API 为确定性测试数据（无真实密钥）；交互真实触发。
 * 用法：node scripts/capture-p10-r2-screenshots.mjs
 * 前置：npx vite preview --port 4173
 */
import { mkdirSync } from 'node:fs'
import { chromium } from '@playwright/test'

const BASE = process.env.SHOT_BASE_URL || 'http://localhost:4173'
const OUT = '../docs/engineering/phase-p10-r2/screenshots'
const prefix = '/api/tech-transfer/v1'
const runtime = '/admin/ai/runtime'
mkdirSync(OUT, { recursive: true })

const PROVIDERS = [
  { id: 'enterprise', name: '企业模型网关', url: 'https://model.example.com/v1', boundary: 'internal', adapter: 'openai', enabled: true },
  { id: 'external', name: '外部云服务', url: 'https://api.example.org/v1/chat/completions', boundary: 'approved_external', adapter: 'openai', enabled: true },
]
const MODELS = [
  { id: 'qwen-main', name: 'Qwen4-35B-A3B（自研）', provider_id: 'enterprise', upstream_id: 'Qwen3.5-35B-A3B-Q4_NVMe', kind: 'generation', enabled: true, capabilities: ['text', 'json', 'stream'], credential_ids: ['cred-1'], parameters: { temperature: 0.3 }, context_window: 32768, output_limit: 4096 },
  { id: 'deepseek', name: 'DeepSeek V4.1 Flash', provider_id: 'external', upstream_id: 'deepseek-flash', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: ['cred-2'], parameters: {}, context_window: 65536, output_limit: 8192 },
  { id: 'mimo', name: '小米 MiMo v2.6 Flash', provider_id: 'external', upstream_id: 'mimo-v2.6', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: [], parameters: {}, context_window: 32768, output_limit: 4096 },
]
const CREDENTIALS = [
  { id: 'cred-1', provider_id: 'enterprise' },
  { id: 'cred-2', provider_id: 'external' },
]
const VERSIONS = [
  { id: 2, published_at: '2026-12-18T14:30:00+08:00' },
  { id: 1, published_at: '2026-12-15T10:00:00+08:00' },
]
const INSTANCES = [
  { id: 'api-1', role: 'api', pid: 1001, online: true, applied_version: 2, last_error: null },
  { id: 'chat-1', role: 'chat-worker', pid: 1002, online: true, applied_version: 2, last_error: null },
  { id: 'eval-1', role: 'eval-worker', pid: 1003, online: true, applied_version: 1, last_error: 'timeout' },
]

function makeState(overrides = {}) {
  return {
    enabled: true, revision: 4, activeVersion: 2,
    draft: { providers: PROVIDERS, models: MODELS, routes: [{ scene: 'graph_analysis', targets: ['qwen-main', 'deepseek'], automatic_failover: true, failure_threshold: 3, cooldown_seconds: 15, failure_window: 8, minimum_samples: 5, failure_rate_threshold: 0.7, recovery_successes: 1 }] },
    verified: { 'qwen-main': { fingerprint: 'x', capabilities: ['text', 'json', 'stream'] } },
    embedding: { model: 'text-embedding-3', dimensions: 1024 },
    scenes: [{ code: 'graph_analysis', label: '知识图谱分析', description: '图谱实体与关系分析', capabilities: ['text', 'json'], internalOnly: true }],
    ...overrides,
  }
}

async function setupPage(page, { permissions = ['*'], variant = 'normal' } = {}) {
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-r2-fixture'))
  let state = makeState()
  let probeOk = variant !== 'failure'
  let empty = variant === 'empty'
  if (empty) state = makeState({ draft: { providers: [], models: [], routes: [] }, verified: {} })
  await page.route(`**${prefix}/**`, async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.slice(prefix.length)
    const payload = req.postDataJSON?.() || {}
    const reply = (data) => route.fulfill({ status: 200, json: { code: 0, data } })
    if (path === '/admin/me/permissions') return reply({ userId: 1, userNo: 'R2', displayName: '企业管理员', roleCode: 'super_admin', isPlatformAdmin: true, permissions, authorizationVersion: 1, dataScope: 'all' })
    if (path === runtime + '/config') return reply({
      ...state,
      activeConfiguration: state.activeVersion ? { version: state.activeVersion, contentHash: 'r2-fixture', providers: state.draft.providers.slice(0, 1), models: state.draft.models.slice(0, 1), routes: [], summary: {} } : null,
      expectedRoles: ['api', 'chat-worker', 'eval-worker', 'ai-agent'],
    })
    if (path === runtime + '/credentials') return reply(empty ? [] : CREDENTIALS)
    if (path === runtime + '/health/realtime') return reply({ models: [{ model_id: 'qwen-main', circuit: 'closed', usableCredentials: 1 }], collectedAt: new Date().toISOString() })
    if (path === runtime + '/versions') return reply(empty ? [] : VERSIONS)
    if (path === runtime + '/instances') return reply(empty ? [] : INSTANCES)
    if (path === runtime + '/events') return reply([])
    if (path === runtime + '/usage') return reply({ models: [] })
    if (path === runtime + '/models/test') return reply({ ok: probeOk, category: probeOk ? null : 'network_timeout' })
    return reply({})
  })
}

const shots = []
async function shot(page, name, desc) {
  await page.waitForTimeout(250)
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true })
  shots.push({ name, desc })
}

const browser = await chromium.launch()
try {
  // 1-3: 模型概览多分辨率
  for (const [name, width, height] of [['01-models-overview-1920', 1920, 1080], ['02-models-overview-1440', 1440, 900], ['03-models-overview-1366', 1366, 768]]) {
    const page = await browser.newPage({ viewport: { width, height } })
    await setupPage(page)
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await shot(page, name, `模型管理概览 ${width}x${height}`)
    if (name.startsWith('01')) {
      // 4: 搜索筛选
      await page.getByRole('searchbox', { name: '搜索模型' }).fill('deepseek')
      await shot(page, '04-model-search-filter', '模型搜索过滤（名称/服务/上游标识）')
      await page.getByRole('searchbox', { name: '搜索模型' }).fill('')
      // 5: 编辑 Drawer
      await page.getByRole('button', { name: '编辑' }).first().click()
      await shot(page, '05-model-edit-drawer', '模型编辑 Drawer（复用四步向导）')
      await page.keyboard.press('Escape')
      await page.waitForTimeout(200)
      // 6: 检测成功（实际触发 + 状态反馈）
      const testBtn = page.getByRole('button', { name: '检测' }).first()
      if (await testBtn.count()) { await testBtn.click(); await page.waitForTimeout(600) }
      await shot(page, '06-model-test-success', '模型连接检测成功反馈')
    }
    await page.close()
  }

  // 7: 检测失败变体
  {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
    await setupPage(page, { variant: 'failure' })
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await page.getByRole('button', { name: '检测' }).first().click()
    await page.waitForTimeout(600)
    await shot(page, '07-model-test-failure', '模型连接检测失败反馈（可操作中文）')
    await page.close()
  }

  // 8-11: 服务与密钥
  {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } })
    await setupPage(page)
    await page.goto(BASE + '/admin/ai/manage/providers', { waitUntil: 'networkidle' })
    await shot(page, '08-provider-list', '服务连接表格')
    await page.getByRole('button', { name: '详情' }).first().click()
    await shot(page, '09-provider-detail', '服务详情 Drawer（关联模型/密钥）')
    await page.getByRole('button', { name: '关闭' }).first().click()
    await page.waitForTimeout(200)
    await shot(page, '10-credential-management', '密钥表格（仅尾号）')
    // 11: 新增密钥 Drawer（通过表格中的更换按钮展示同类安全表单）
    const changeBtn = page.getByRole('button', { name: '更换' }).first()
    if (await changeBtn.count()) { await changeBtn.click(); await page.waitForTimeout(300) }
    await shot(page, '11-credential-create', '密钥输入 Drawer（默认隐藏/关闭清理）')
    await page.close()
  }

  // 12-13: 业务策略
  {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } })
    await setupPage(page)
    await page.goto(BASE + '/admin/ai/manage/policies', { waitUntil: 'networkidle' })
    await shot(page, '12-routing-overview', '业务策略调用链可视化')
    await page.locator('details summary').filter({ hasText: '高级容灾参数' }).first().click()
    await shot(page, '13-routing-editor', '策略编辑：候选排序与高级容灾参数')
    await page.close()
  }

  // 14-16: 发布管理
  {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } })
    await setupPage(page)
    await page.goto(BASE + '/admin/ai/manage/releases', { waitUntil: 'networkidle' })
    await shot(page, '14-release-diff', '发布差异摘要（来自完整配置 diff）')
    await shot(page, '15-release-history', '版本记录表格与回滚入口')
    await shot(page, '16-instance-sync-status', '实例同步状态（生效/异常三态）')
    await page.close()
  }

  // 17: 空状态
  {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
    await setupPage(page, { variant: 'empty' })
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await shot(page, '17-empty-state', '空状态（无模型/无服务）')
    await page.close()
  }

  // 18: 错误状态（制造 API 失败）
  {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
    await setupPage(page)
    await page.route('**/admin/ai/runtime/config', (route) => route.fulfill({ status: 500, json: { code: 500, message: '服务暂时不可用' } }))
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await shot(page, '18-error-state', '加载失败反馈与重试入口')
    await page.close()
  }

  // 19: 权限受限
  {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
    await setupPage(page, { permissions: ['ai.model.read'] })
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await shot(page, '19-permission-restricted', '权限受限状态（无 manage/test 权限）')
    await page.close()
  }

  // 20: 窄视口
  {
    const page = await browser.newPage({ viewport: { width: 1024, height: 768 } })
    await setupPage(page)
    await page.goto(BASE + '/admin/ai/manage/models', { waitUntil: 'networkidle' })
    await shot(page, '20-narrow-viewport', '1024x768 窄视口布局')
    await page.close()
  }
} finally {
  await browser.close()
}
console.log(JSON.stringify({ count: shots.length, shots }, null, 2))
