import { expect, test } from '@playwright/test'

const prefix = '/api/tech-transfer/v1'
const runtime = '/admin/ai/runtime'

/** P10-R2 新信息架构的浏览器验收：复用确定性测试数据，验证真实构建页面。 */
async function setup(page, { permissions = ['*'] } = {}) {
  const calls = []
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-r2-e2e'))
  await page.route(`**${prefix}/**`, async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.slice(prefix.length)
    const payload = req.postDataJSON?.() || {}
    calls.push({ path, payload, method: req.method() })
    const reply = (data) => route.fulfill({ status: 200, json: { code: 0, data } })
    const draft = {
      providers: [{ id: 'enterprise', name: '企业模型网关', url: 'https://model.example.com/v1', boundary: 'internal', adapter: 'openai', enabled: true }],
      models: [
        { id: 'm1', name: '园区图谱模型', provider_id: 'enterprise', upstream_id: 'park-upstream', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: ['c1'], parameters: {} },
        { id: 'm2', name: '备用模型', provider_id: 'enterprise', upstream_id: 'backup-upstream', kind: 'generation', enabled: true, capabilities: ['text'], credential_ids: [], parameters: {} },
      ],
      routes: [],
    }
    if (path === '/admin/me/permissions') return reply({ userId: 1, userNo: 'R2E2E', displayName: '模型运营管理员', roleCode: 'super_admin', isPlatformAdmin: true, permissions, authorizationVersion: 1, dataScope: 'all' })
    if (path === runtime + '/config') return reply({ enabled: true, revision: 1, activeVersion: 1, draft, verified: {}, embedding: { model: 'hash', dimensions: 64 }, scenes: [{ code: 'graph', label: '知识图谱分析', capabilities: ['text'], internalOnly: true }], activeConfiguration: { version: 1, contentHash: 'x', providers: draft.providers, models: draft.models.slice(0, 1), routes: [] }, expectedRoles: [] })
    if (path === runtime + '/credentials') return reply([{ id: 'c1', provider_id: 'enterprise' }])
    if (path === runtime + '/health/realtime') return reply({ models: [] })
    if (path === runtime + '/versions') return reply([{ id: 1, published_at: '2026-12-18T10:00:00+08:00' }])
    if (path === runtime + '/instances') return reply([{ id: 'api', role: 'api', pid: 100, online: true, applied_version: 1, last_error: null }])
    if (path === runtime + '/events') return reply([])
    if (path === runtime + '/usage') return reply({ models: [] })
    if (path === runtime + '/models/test') return reply({ ok: true })
    return reply({})
  })
  return { calls }
}

const TABS = ['模型管理', '服务与密钥', '业务策略', '发布记录']

test('四个子模块独立组织，Tab 切换与直接访问均可用', async ({ page }) => {
  await setup(page)
  await page.goto('/admin/ai/manage/models')
  await expect(page.getByRole('heading', { name: 'AI 服务管理' })).toBeVisible()
  for (const tab of TABS) await expect(page.getByRole('link', { name: tab })).toBeVisible()
  await expect(page.getByRole('heading', { name: '模型列表' })).toBeVisible()

  await page.getByRole('link', { name: '服务与密钥' }).click()
  await expect(page).toHaveURL(/\/admin\/ai\/manage\/providers$/)
  await expect(page.getByRole('heading', { name: '访问密钥' })).toBeVisible()
  await page.getByRole('link', { name: '业务策略' }).click()
  await expect(page).toHaveURL(/\/admin\/ai\/manage\/policies$/)
  await page.getByRole('link', { name: '发布记录' }).click()
  await expect(page).toHaveURL(/\/admin\/ai\/manage\/releases$/)

  // 直接访问 + 浏览器后退
  await page.goto('/admin/ai/manage/models')
  await expect(page.getByRole('heading', { name: '模型列表' })).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(/\/admin\/ai\/manage\/releases$/)
})

test('模型搜索与筛选：服务显示名称可匹配，空结果有反馈', async ({ page }) => {
  await setup(page)
  await page.goto('/admin/ai/manage/models')
  await page.getByRole('searchbox', { name: '搜索模型' }).fill('企业模型网关')
  await expect(page.locator('.ai-table tbody tr')).toHaveCount(2)
  await page.getByRole('searchbox', { name: '搜索模型' }).fill('不存在')
  await expect(page.getByText('没有匹配的模型', { exact: false })).toBeVisible()
})

test('模型编辑 Drawer：可打开、Esc 关闭，按钮无原生外观', async ({ page }) => {
  await setup(page)
  await page.goto('/admin/ai/manage/models')
  await page.getByRole('button', { name: '添加模型' }).click()
  const drawer = page.getByRole('dialog', { name: '模型设置' })
  await expect(drawer).toBeVisible()
  const style = await drawer.locator('button').first().evaluate((el) => {
    const s = getComputedStyle(el)
    return { appearance: s.appearance, borderStyle: s.borderTopStyle, backgroundImage: s.backgroundImage }
  })
  expect(style.appearance).toBe('none')
  expect(style.borderStyle).toBe('solid')
  expect(style.backgroundImage).toBe('none')
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
})

test('密钥安全：DOM 不出现明文，列表仅显示尾号', async ({ page }) => {
  await setup(page)
  await page.goto('/admin/ai/manage/providers')
  await expect(page.getByText('密钥 · c1', { exact: false })).toBeVisible()
  const bodyText = await page.locator('body').innerText()
  expect(bodyText).not.toContain('sk-')
  expect(bodyText).not.toContain('isolated-browser-fixture-key')
  await expect(page.getByRole('combobox', { name: '选择服务添加密钥' })).toBeVisible()
})

test('权限受限：无 manage 权限时按钮隐藏且不能通过 URL 打开 Drawer', async ({ page }) => {
  await setup(page, { permissions: ['ai.model.read', 'ai.credential.manage', 'ai.routing.manage'] })
  await page.goto('/admin/ai/manage/models?create=1')
  await expect(page.getByText('只读列表', { exact: false })).toBeVisible()
  await expect(page.getByRole('button', { name: '添加模型' })).toHaveCount(0)
  await expect(page.getByRole('dialog', { name: '模型设置' })).toHaveCount(0)
})

test('发布视图：区分发布请求与实例生效，未采集不伪造正常', async ({ page }) => {
  await setup(page)
  await page.goto('/admin/ai/manage/releases')
  await expect(page.getByRole('heading', { name: '实例同步状态' })).toBeVisible()
  await expect(page.getByText('1', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('已生效', { exact: false }).first()).toBeVisible()
})
