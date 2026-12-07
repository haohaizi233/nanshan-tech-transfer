import { expect, test } from '@playwright/test'

const api = '/api/tech-transfer/v1'
const password = process.env.E2E_BROWSER_PASSWORD

async function login(page, username) {
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill(username)
  await page.getByPlaceholder('请输入密码').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\//)
}

function watchErrors(page, errors) {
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
    if (path.startsWith(api) && response.status() >= 500) {
      errors.push(`${response.status()} ${path}`)
    }
  })
}

test('admin transfer workbench and knowledge graph end-to-end flows', async ({ page }) => {
  expect(password, 'Use the isolated admin E2E launcher').toBeTruthy()
  const errors = []
  watchErrors(page, errors)

  await login(page, 'e2e_admin')

  // 1. 技术经理人工作台：漏斗总览 -> 线索管理 -> 转化项目与里程碑
  await page.goto('/admin/transfer-workbench')
  await expect(page.getByRole('heading', { name: '技术经理人工作台' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '全链路转化漏斗' })).toBeVisible()

  await page.getByRole('button', { name: '线索管理' }).click()
  await page.getByPlaceholder('线索摘要').fill('E2E 浏览器转化线索')
  const createLeadResp = page.waitForResponse(
    r => new URL(r.url()).pathname === `${api}/admin/transfer-ops/leads` && r.request().method() === 'POST',
  )
  await page.getByRole('button', { name: '创建线索' }).click()
  expect((await createLeadResp).status()).toBe(200)
  await expect(page.getByText('E2E 浏览器转化线索').first()).toBeVisible()

  await page.getByRole('button', { name: '转化项目与里程碑' }).click()
  await page.getByPlaceholder('项目名称').fill('E2E 浏览器转化项目')
  const createProjResp = page.waitForResponse(
    r => new URL(r.url()).pathname === `${api}/admin/transfer-ops/projects` && r.request().method() === 'POST',
  )
  await page.getByRole('button', { name: '创建项目' }).click()
  expect((await createProjResp).status()).toBe(200)
  await expect(page.getByText('E2E 浏览器转化项目').first()).toBeVisible()

  await page.getByRole('button', { name: '管理里程碑' }).first().click()
  await page.getByPlaceholder('新增里程碑标题').fill('E2E 签约里程碑')
  const addMsResp = page.waitForResponse(
    r => /\/admin\/transfer-ops\/projects\/\d+\/milestones$/.test(new URL(r.url()).pathname) && r.request().method() === 'POST',
  )
  await page.getByRole('button', { name: '添加里程碑' }).click()
  expect((await addMsResp).status()).toBe(200)
  await expect(page.getByText('E2E 签约里程碑').first()).toBeVisible()

  // 2. 科技知识图谱：自动构建同步 + 产业供需情报展示
  await page.goto('/admin/knowledge-graph')
  await expect(page.getByRole('heading', { name: '科技知识图谱' })).toBeVisible()
  const buildResp = page.waitForResponse(
    r => new URL(r.url()).pathname === `${api}/admin/knowledge-graph/build` && r.request().method() === 'POST',
  )
  await page.getByRole('button', { name: '自动构建' }).click()
  expect((await buildResp).status()).toBe(200)
  await expect(page.getByText(/本次同步：/)).toBeVisible()
  await page.getByRole('button', { name: '产业供需分析' }).click()
  await expect(page.getByRole('heading', { name: '产业供需缺口分析' })).toBeVisible()

  expect(errors).toEqual([])
})
