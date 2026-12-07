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
  page.on('pageerror', (error) => errors.push(error.name))
  page.on('console', (message) => {
    if (/^\[(app errorHandler|unhandledrejection)\]/.test(message.text())) {
      const summary = message.text()
        .split('\n', 1)[0]
        .replaceAll(password || '___', '[redacted]')
        .replace(/\beyJ[\w.-]+/g, '[redacted]')
      errors.push(summary.slice(0, 240))
    }
  })
  page.on('response', (response) => {
    const path = new URL(response.url()).pathname
    if (path.startsWith(api) && response.status() >= 500) {
      errors.push(`${response.status()} ${path}`)
    }
  })
}

test('knowledge graph explorer workbench renders canvas, side tabs, governance and industry intelligence', async ({ page }) => {
  expect(password, 'Use the isolated admin E2E launcher').toBeTruthy()
  const errors = []
  watchErrors(page, errors)

  await login(page, 'e2e_admin')
  await page.goto('/admin/knowledge-graph')

  await expect(page.getByRole('heading', { name: '科技知识图谱' })).toBeVisible()
  await expect(page.getByRole('button', { name: '自动构建' })).toBeVisible()
  await expect(page.getByRole('button', { name: '同步图谱' })).toBeVisible()

  // 图谱探索工作区与右侧三标签
  await expect(page.getByRole('button', { name: '图谱探索' })).toBeVisible()
  await expect(page.getByRole('button', { name: '节点详情' })).toBeVisible()
  await expect(page.getByRole('button', { name: '路径分析' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'AI 分析' })).toBeVisible()

  // 切换到路径分析与 AI 分析
  await page.getByRole('button', { name: '路径分析' }).click()
  await expect(page.getByRole('button', { name: '查找路径' })).toBeVisible()

  await page.getByRole('button', { name: 'AI 分析' }).click()
  await expect(page.getByPlaceholder(/输入自然语言问题/)).toBeVisible()

  // 关系治理与产业供需分析标签页
  await page.getByRole('button', { name: '关系治理' }).click()
  await expect(page.getByRole('heading', { name: /关系边治理/ })).toBeVisible()

  await page.getByRole('button', { name: '产业供需分析' }).click()
  await expect(page.getByRole('heading', { name: '产业供需缺口分析' })).toBeVisible()

  expect(errors, `Unexpected runtime errors: ${errors.join('; ')}`).toEqual([])
})
