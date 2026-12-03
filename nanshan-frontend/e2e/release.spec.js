import { expect, test } from '@playwright/test'
import { writeFile } from 'node:fs/promises'

const api = '/api/tech-transfer/v1'
const password = process.env.E2E_BROWSER_PASSWORD

async function login(page, username) {
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill(username)
  await page.getByPlaceholder('请输入密码').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\//)
  return page.evaluate(() => ({ Authorization: `Bearer ${localStorage.getItem('nanshan_admin_token')}` }))
}

async function waitForWrite(page, path, action, expected = 200, method = 'POST') {
  const response = page.waitForResponse(r => new URL(r.url()).pathname === `${api}${path}` && r.request().method() === method)
  await action()
  const completed = await response
  expect(completed.status(), path).toBe(expected)
  return (await completed.json()).data
}

async function authorize(page, title) {
  const dialog = page.getByRole('dialog', { name: title })
  await expect(dialog).toBeVisible()
  await dialog.locator('input[type=password]').fill(password)
  await waitForWrite(page, '/me/security/step-up/verify',
    () => dialog.getByRole('button', { name: '确认验证并继续' }).click())
}

async function dismissNotice(page) {
  const notice = page.locator('.app-dialog').getByRole('button', { name: '知道了', exact: true })
  await expect(notice).toBeVisible()
  await notice.click()
}

function watchErrors(page, errors, requests) {
  page.on('pageerror', error => errors.push(error.name))
  page.on('console', message => {
    if (/^\[(app errorHandler|unhandledrejection)\]/.test(message.text())) {
      const summary = message.text().split('\n', 1)[0]
        .replaceAll(password || '___', '[redacted]')
        .replace(/\beyJ[\w.-]+/g, '[redacted]')
      errors.push(summary.slice(0, 240))
    }
  })
  page.on('response', response => {
    const path = new URL(response.url()).pathname
    if (!path.startsWith(api)) return
    requests.push({ method: response.request().method(), path, status: response.status() })
    if (response.status() >= 500) errors.push(`${response.status()} ${path}`)
  })
}

test('real admin publishes configuration, strategy and taxonomy and revokes a restricted admin', async ({ page, browser }, info) => {
  expect(password, 'Use the isolated admin E2E launcher').toBeTruthy()
  const errors = []
  const requests = []
  watchErrors(page, errors, requests)
  const admin = await login(page, 'e2e_admin')
  const role = await page.request.post(`${api}/admin/system/roles`, {
    headers: admin, data: { code: 'release_reader', name: 'Release reader', permissions: ['ai.strategy.read'] },
  })
  expect(role.status()).toBe(201)
  try {
    await page.goto('/admin/system/roles')
    await page.getByRole('button', { name: /Release reader/ }).click()
    await page.getByPlaceholder('角色说明').fill('Release integration')
    await waitForWrite(page, '/admin/system/roles/release_reader', async () => {
      await page.getByRole('button', { name: '保存权限矩阵' }).click()
      await authorize(page, '修改角色权限二次认证')
    }, 200, 'PATCH')
    await dismissNotice(page)

    await page.goto('/admin/system/administrators')
    await page.getByRole('button', { name: '+ 新增授权' }).click()
    await page.getByPlaceholder('如 U202600001 或用户 ID').fill('e2e_reader')
    const grantDialog = page.getByRole('dialog', { name: '授予后台管理员权限' })
    await grantDialog.locator('select').first().selectOption('release_reader')
    await page.getByPlaceholder('必填，将记入安全审计日志').fill('Browser release integration')
    const restricted = await waitForWrite(page, '/admin/system/administrators', async () => {
      await grantDialog.getByRole('button', { name: '确认提交' }).click()
      await authorize(page, '新增管理员二次认证')
    }, 201)
    await expect(page.getByText('授予后台管理员权限', { exact: true })).toBeHidden()
    await page.goto('/admin/system/config')
    await waitForWrite(page, '/admin/system/config/drafts',
      () => page.getByRole('button', { name: '保存草稿', exact: true }).click(), 201)
    await dismissNotice(page)
    await expect(page.getByRole('button', { name: '发布生效', exact: true })).toBeEnabled()
    const config = await (await page.request.get(`${api}/admin/system/config`, { headers: admin })).json()
    await waitForWrite(page, `/admin/system/config/drafts/${config.data.draft.id}/publish`, async () => {
      await page.getByRole('button', { name: '发布生效', exact: true }).click()
      await authorize(page, '发布平台配置二次认证')
    })
    await dismissNotice(page)

    await page.goto('/admin/ai/strategy')
    const draft = await waitForWrite(page, '/admin/ai/strategies',
      () => page.getByRole('button', { name: '+ 复制为草稿' }).click(), 201)
    await dismissNotice(page)
    const published = await waitForWrite(page, `/admin/ai/strategies/${draft.id}/publish`, async () => {
      await page.getByRole('button', { name: '发布生效', exact: true }).click()
      await authorize(page, '发布 AI 推荐策略二次认证')
    })
    expect(published.versionNo).toBe(draft.versionNo)
    await dismissNotice(page)
    await expect(page.locator('.ver-list').getByText('生效中')).toHaveCount(1)

    const later = await waitForWrite(page, '/admin/ai/strategies',
      () => page.getByRole('button', { name: '+ 复制为草稿' }).click(), 201)
    await dismissNotice(page)
    await waitForWrite(page, `/admin/ai/strategies/${later.id}/publish`, async () => {
      await page.getByRole('button', { name: '发布生效', exact: true }).click()
      await authorize(page, '发布 AI 推荐策略二次认证')
    })
    await dismissNotice(page)
    const original = page.locator('.ver-item').filter({ hasText: published.versionNo })
    await original.click()
    await waitForWrite(page, `/admin/ai/strategies/${published.id}/rollback`, async () => {
      await page.getByRole('button', { name: '回滚至此版本' }).click()
      await authorize(page, '回滚 AI 推荐策略二次认证')
    })
    await expect(original.getByText('生效中')).toBeVisible()

    await page.getByRole('button', { name: '行业术语词库' }).click()
    await page.getByRole('button', { name: '+ 新增术语' }).click()
    const taxDialog = page.getByRole('dialog', { name: '新增术语' })
    await taxDialog.locator('input').first().fill('工业质检集成词')
    await waitForWrite(page, '/admin/ai/taxonomy', () => taxDialog.getByRole('button', { name: '保存', exact: true }).click(), 201)
    const taxonomy = await waitForWrite(page, '/admin/ai/taxonomy/publish', async () => {
      await page.getByRole('button', { name: '发布词库', exact: true }).click()
      await authorize(page, '发布行业词库二次认证')
    })
    await dismissNotice(page)
    await expect(page.getByText(`线上版本 ${taxonomy.versionNo}`, { exact: false })).toBeVisible()

    await page.getByRole('button', { name: '+ 新增术语' }).click()
    await taxDialog.locator('input').first().fill('后续词库版本')
    await waitForWrite(page, '/admin/ai/taxonomy', () => taxDialog.getByRole('button', { name: '保存', exact: true }).click(), 201)
    await waitForWrite(page, '/admin/ai/taxonomy/publish', async () => {
      await page.getByRole('button', { name: '发布词库', exact: true }).click()
      await authorize(page, '发布行业词库二次认证')
    })
    await dismissNotice(page)
    await waitForWrite(page, `/admin/ai/taxonomy/versions/${taxonomy.id}/rollback`, async () => {
      await page.getByRole('listitem').filter({ hasText: taxonomy.versionNo }).getByRole('button', { name: '回滚' }).click()
      await authorize(page, '回滚行业词库二次认证')
    })
    await dismissNotice(page)
    await expect(page.getByText(`线上版本 ${taxonomy.versionNo}`, { exact: false })).toBeVisible()

    const reader = await browser.newPage({ baseURL: process.env.E2E_BROWSER_BASE_URL })
    try {
      watchErrors(reader, errors, requests)
      const readerHeaders = await login(reader, 'e2e_reader')
      await expect(reader).toHaveURL(/\/admin\/ai\/strategy$/)
      await expect(reader.getByRole('button', { name: '+ 复制为草稿' })).toBeDisabled()
      await reader.goto('/admin/system/unknown')
      await expect(reader).not.toHaveURL(/\/admin\/system\/unknown/)
      expect((await reader.request.post(`${api}/admin/ai/strategies`, {
        headers: readerHeaders, data: { name: 'Denied draft' },
      })).status()).toBe(403)

      const turnId = 'browser-real-recommendation'
      const sent = await reader.request.post(`${api}/ai/chat`, {
        headers: { ...readerHeaders, Prefer: 'respond-async' }, data: { message: '寻找机器视觉质检成果', turnId },
      })
      expect(sent.status()).toBe(202)
      let recommendationId
      await expect.poll(async () => {
        const response = await reader.request.get(`${api}/ai/chat/turns/${turnId}`, { headers: readerHeaders })
        const { data } = await response.json()
        recommendationId = data?.recommendationId
        return data?.status
      }, { timeout: 45000 }).toBe('succeeded')
      expect(recommendationId).toMatch(/^rec-/)
      const record = await (await page.request.get(`${api}/admin/ai/recommendations/${recommendationId}`, { headers: admin })).json()
      expect(record.data.strategyVersion).toBe(published.versionNo)
      expect(record.data.taxonomyVersion).toBe(taxonomy.versionNo)

      const syncChat = await reader.request.post(`${api}/ai/chat`, {
        headers: readerHeaders, data: { message: '随便说点什么听听', turnId: 'browser-sync-usage' },
      })
      expect(syncChat.status()).toBe(200)
      const usage = await (await page.request.get(`${api}/admin/ai/usage`, { headers: admin })).json()
      expect(usage.data.reportedCalls).toBeGreaterThan(0)
      expect(usage.data.totalTokens).toBeGreaterThan(0)

      await reader.goto('/admin/ai/strategy')
      const action = `/admin/system/administrators/${restricted.userId}/disable`
      const operation = { reason: 'Browser revocation verification' }
      const before = await (await page.request.post(`${api}/me/security/step-up/prepare`, {
        headers: admin, data: { purpose: 'admin_disable', targetResource: String(restricted.userId), operation },
      })).json()
      const issued = await (await page.request.post(`${api}/me/security/step-up/verify`, {
        headers: admin, data: { ...before.data, context: undefined, purpose: 'admin_disable', method: 'password', currentPassword: password, operation },
      })).json()
      const revoked = await page.request.post(`${api}${action}`, {
        headers: { ...admin, 'X-Step-Up-Grant': issued.data.stepUpGrant }, data: operation,
      })
      expect(revoked.status()).toBe(200)
      await reader.reload()
      await expect(reader).toHaveURL(/\/login/)
    } finally {
      await reader.close()
    }
    expect(errors).toEqual([])
  } finally {
    const trace = info.outputPath('sanitized-api-trace.json')
    await writeFile(trace, JSON.stringify({ requests, errors }, null, 2))
    await info.attach('sanitized API trace', { path: trace, contentType: 'application/json' })
  }
})
