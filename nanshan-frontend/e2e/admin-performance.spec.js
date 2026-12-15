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

test('admin navigation hot permission cache, KeepAlive filter preservation, rapid click, sidebar toggle, and KG lifecycle', async ({ page }) => {
  expect(password, 'Use the isolated admin E2E launcher').toBeTruthy()

  let permissionCalls = 0
  await page.route(`**${api}/admin/me/permissions`, async (route) => {
    permissionCalls += 1
    await route.continue()
  })

  await login(page, 'e2e_admin')
  const callsAfterLogin = permissionCalls

  // 1. 连续切换多个合法菜单：权限热缓存期间阻塞式权限请求应为 0，每个目标路由正确提交
  const menus = [
    ['成果管理', /\/admin\/achievements$/],
    ['需求管理', /\/admin\/requirements$/],
    ['机构管理', /\/admin\/institutions$/],
    ['用户管理', /\/admin\/users$/],
    ['AI 服务管理', /\/admin\/ai\/overview$/, 'AI 服务管理'],
    ['系统管理', /\/admin\/system\//],
    ['成果管理', /\/admin\/achievements$/],
  ]
  for (const [label, urlRegex, heading = label] of menus) {
    await page.locator('.sidebar .menu-item', { hasText: label }).click()
    await expect(page).toHaveURL(urlRegex)
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible()
  }
  expect(permissionCalls - callsAfterLogin).toBe(0)

  // 2. KeepAlive 筛选条件保留：在成果管理输入关键词后切换再返回，关键词仍保留
  const keywordInput = page.locator('.achievement-page input[placeholder*="关键词"], .achievement-page .filter-card input').first()
  await keywordInput.fill('智能制造')
  await page.locator('.sidebar .menu-item', { hasText: '需求管理' }).click()
  await expect(page).toHaveURL(/\/admin\/requirements$/)
  await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
  await expect(page).toHaveURL(/\/admin\/achievements$/)
  await expect(keywordInput).toHaveValue('智能制造')

  // 3. 快速连续点击多个菜单：最终提交最后目标，不残留中间导航状态
  await page.locator('.sidebar .menu-item', { hasText: '机构管理' }).click()
  await page.locator('.sidebar .menu-item', { hasText: '用户管理' }).click()
  await page.locator('.sidebar .menu-item', { hasText: '需求管理' }).click()
  await expect(page).toHaveURL(/\/admin\/requirements$/)
  await expect(page.getByRole('heading', { name: '需求管理' })).toBeVisible()

  // 4. 侧边栏连续折叠展开 20 次：布局与页面不崩溃
  for (let i = 0; i < 20; i += 1) {
    await page.locator('.sidebar .collapse-button').click()
  }
  await expect(page.locator('.sidebar')).toBeVisible()

  // 5. 科技知识图谱进入与离开：画布渲染且退出后无错误
  await page.locator('.sidebar .menu-item', { hasText: '科技知识图谱' }).click()
  await expect(page).toHaveURL(/\/admin\/knowledge-graph$/)
  await expect(page.getByRole('heading', { name: '科技知识图谱' })).toBeVisible()
  await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
  await expect(page).toHaveURL(/\/admin\/achievements$/)
  await expect(page.getByRole('heading', { name: '成果管理' })).toBeVisible()
})
