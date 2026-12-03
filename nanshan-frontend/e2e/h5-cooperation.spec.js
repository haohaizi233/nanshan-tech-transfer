import { expect, test } from '@playwright/test'

const api = '/api/tech-transfer/v1'

test('built H5 sends the same recommendation from chat through cooperation and funnel', async ({ page, request }) => {
  await page.setViewportSize({ width: 414, height: 900 })
  async function login(username) {
    const response = await request.post(`${api}/auth/login`, {
      data: { username, password: process.env.E2E_BROWSER_PASSWORD },
    })
    expect(response.status()).toBe(200)
    return (await response.json()).data
  }
  const session = await login('e2e_reader')
  const admin = await login('e2e_admin')
  const authorization = { Authorization: `Bearer ${admin.accessToken}` }
  await page.addInitScript(({ accessToken, refreshToken, expiresIn, user }) => {
    const values = {
      tt_access_token: accessToken,
      tt_refresh_token: refreshToken,
      tt_token_expires_at: Date.now() + expiresIn * 1000,
      tt_current_user: user,
      tt_auth_mode: 'account',
    }
    for (const [key, data] of Object.entries(values)) {
      if (data === undefined) continue
      const value = typeof data === 'string' ? data : JSON.stringify({ type: typeof data, data })
      localStorage.setItem(key, value)
    }
  }, session)
  const apiResponse = (path, method = 'POST') => page.waitForResponse(
    response => new URL(response.url()).pathname === api + path && response.request().method() === method,
  )

  const impression = apiResponse('/ai/cards/impression')
  await page.goto('/h5/#/subpackages/tech-transfer/pages/ai-match/ai-match')
  await expect(page.getByText('AI 智能匹配', { exact: true })).toBeVisible()
  await page.locator('.composer__input input').fill('帮我找人工智能辅助质检相关的科技成果')
  await page.locator('.composer__btn').click()
  const card = page.locator('.tracked-recommendation-card').filter({ hasText: '人工智能辅助质检系统' })
  await expect(card).toBeVisible({ timeout: 30000 })
  await card.scrollIntoViewIfNeeded()
  const seen = await impression
  expect(seen.status()).toBe(200)
  const recommendationId = await card.getAttribute('data-recommendation-id')
  expect(seen.request().postDataJSON()).toMatchObject({ recommendationId })

  await page.reload()
  await expect(card).toHaveAttribute('data-recommendation-id', recommendationId)
  const click = apiResponse('/ai/cards/click')
  await card.click()
  const clicked = await click
  expect(clicked.status()).toBe(200)
  expect(clicked.request().postDataJSON()).toMatchObject({ recommendationId })
  await page.getByText('我要对接', { exact: true }).click()
  await page.getByText('申请对接', { exact: true }).click()
  await page.locator('.sheet-option').first().click()
  const cooperation = apiResponse('/cooperations')
  await page.getByText('提交对接意向', { exact: true }).click()
  const created = await cooperation
  expect(created.status()).toBe(201)
  expect(created.request().postDataJSON()).toMatchObject({ recommendationId, contactShareConsent: true })

  const funnel = await request.get(`${api}/admin/ai/funnel`, { headers: authorization })
  expect(funnel.status()).toBe(200)
  const { data } = await funnel.json()
  expect(Object.fromEntries(data.stages.map(stage => [stage.key, stage.count]))).toMatchObject({
    impression: 1, clicked: 1, cooperation: 1,
  })
})
