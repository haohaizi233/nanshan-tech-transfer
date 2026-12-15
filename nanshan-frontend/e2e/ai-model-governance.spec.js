import { expect, test } from '@playwright/test'

const prefix = '/api/tech-transfer/v1'
const runtime = '/admin/ai/runtime'

async function setup(page, permissions = ['*']) {
  const calls = []
  const state = {
    enabled: true, revision: 0, activeVersion: null,
    draft: {
      providers: [{ id: 'enterprise', name: '企业模型网关', url: 'https://model.example/v1', boundary: 'internal', enabled: true }],
      models: [], routes: [],
    },
    verified: {}, embedding: { model: 'hash', dimensions: 64 },
    scenes: [{ code: 'graph_analysis', label: '知识图谱分析', capabilities: ['text', 'json'], internalOnly: true }],
  }
  const credentials = []
  const history = []
  let probePassed = false
  await page.addInitScript(() => localStorage.setItem('nanshan_admin_token', 'p10-browser-fixture'))
  await page.route(`**${prefix}/**`, async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname.slice(prefix.length)
    const payload = request.postDataJSON()
    calls.push({ path, payload })
    const reply = data => route.fulfill({ status: 200, json: { code: 0, data } })
    if (path === '/admin/me/permissions') {
      return reply({ userId: 1, userNo: 'P10-FIXTURE', displayName: '模型运营管理员',
        roleCode: 'super_admin', isPlatformAdmin: true, permissions, authorizationVersion: 1, dataScope: 'all' })
    }
    if (path === runtime + '/config') return reply(state)
    if (path === runtime + '/draft') {
      state.draft = payload.configuration
      state.revision += 1
      return reply({ revision: state.revision })
    }
    if (path === runtime + '/credentials') {
      if (request.method() === 'POST') {
        expect(payload.secret).toBe('isolated-browser-fixture-key')
        credentials.push({ id: payload.id, provider_id: payload.providerId })
        return reply({ id: payload.id })
      }
      return reply(credentials)
    }
    if (path === runtime + '/models/test') {
      if (probePassed) {
        state.verified[payload.modelId] = { capabilities: ['text', 'json'] }
        return reply({ ok: true, capabilities: ['text', 'json'] })
      }
      probePassed = true
      return reply({ ok: false, category: 'credential_invalid' })
    }
    if (path === runtime + '/draft/validate') return reply({ valid: true })
    if (path === runtime + '/versions') return reply(history)
    if (path === runtime + '/draft/publish') {
      state.activeVersion = 2
      state.revision += 1
      history.unshift({ id: 2, published_at: '2026-12-15T00:00:00Z' })
      return reply({ version: 2 })
    }
    if (path === runtime + '/instances') {
      return reply(state.activeVersion ? [
        { id: 'api', role: 'api', pid: 100, online: true, applied_version: 2 },
        { id: 'agent', role: 'ai-agent', pid: 101, online: true, applied_version: 1 },
      ] : [])
    }
    if (path === '/me/security') return reply({ stepUpMethods: ['password'] })
    if (path === '/me/security/step-up/prepare') {
      return reply({ targetResource: payload.targetResource, requestDigest: 'p10-browser-digest' })
    }
    if (path === '/me/security/step-up/verify') return reply({ stepUpGrant: 'p10-browser-grant' })
    return reply({})
  })
  return { calls, state }
}

async function stepUp(page) {
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await dialog.locator('input[type=password]').fill('fixture-session-password')
  await dialog.getByRole('button', { name: /确认|验证/ }).last().click()
}

test('模型草稿、密钥录入、真实页面检测反馈、业务分配与部分实例生效', async ({ page }, testInfo) => {
  const { calls, state } = await setup(page)
  await page.goto('/admin/ai/models')
  await expect(page.getByRole('heading', { name: '模型管理', exact: true })).toBeVisible()
  await expect(page.getByText('没有匹配的模型。', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: '添加密钥' }).click()
  const keyInput = page.getByLabel('服务提供方的访问密钥')
  await expect(keyInput).toHaveAttribute('type', 'password')
  await keyInput.fill('isolated-browser-fixture-key')
  await page.getByRole('button', { name: '验证身份并保存' }).click()
  await stepUp(page)
  await expect(page.getByText('密钥已保存。', { exact: false })).toBeVisible()
  const prepare = calls.find(call => call.path.endsWith('/step-up/prepare'))
  expect(prepare.payload.operation).not.toHaveProperty('secret')
  expect(prepare.payload.operation.secretHash).toMatch(/^[0-9a-f]{64}$/)

  await page.getByRole('button', { name: '添加模型' }).click()
  await page.getByLabel('显示名称').fill('园区图谱模型')
  await page.getByLabel('内部标识').fill('park-graph')
  await page.getByLabel('连接服务', { exact: true }).selectOption('enterprise')
  await page.getByLabel('模型名称', { exact: true }).fill('park-graph-upstream')
  await page.getByLabel('主访问密钥').selectOption({ index: 1 })
  await page.getByLabel('在草稿中启用模型').check()
  await page.getByLabel('回答风格').selectOption({ label: '均衡表现' })
  await page.getByRole('button', { name: '保存模型草稿' }).click()
  await expect(page.getByRole('heading', { name: '园区图谱模型' })).toBeVisible()
  expect(state.draft.models[0].parameters.temperature).toBe(0.4)
  await page.getByRole('button', { name: '检测模型' }).click()
  await expect(page.getByRole('alert')).toContainText('访问密钥验证失败')
  await page.getByRole('button', { name: '检测模型' }).click()
  await expect(page.getByRole('status')).toContainText('模型检测通过')
  await page.screenshot({ path: testInfo.outputPath('model-management.png'), fullPage: true })

  await page.getByRole('link', { name: '服务策略' }).click()
  await page.getByRole('combobox', { name: '添加候选模型' }).selectOption('park-graph')
  await page.getByRole('button', { name: '保存分配草稿' }).click()
  await expect(page.getByRole('status')).toContainText('业务分配草稿已保存')
  await page.getByRole('button', { name: '验证并发布' }).click()
  await stepUp(page)
  await expect(page.getByText('1 / 2 个在线实例已生效')).toBeVisible()
  await page.reload()
  await expect(page.getByText('首选 · 园区图谱模型')).toBeVisible()
  await expect(page.getByText('1 / 2 个在线实例已生效')).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('service-policy.png'), fullPage: true })
})

test('普通推荐运营员无法进入模型治理路由', async ({ page }) => {
  await setup(page, ['ai.overview.read'])
  await page.goto('/admin/ai/models')
  await expect(page).not.toHaveURL(/\/admin\/ai\/models$/)
  await expect(page.getByRole('link', { name: '模型管理' })).toHaveCount(0)
})
