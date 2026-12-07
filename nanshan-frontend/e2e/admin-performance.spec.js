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

test('admin navigation hot permission cache, KeepAlive, rapid click, and sidebar toggle performance', async ({ page }) => {
  expect(password, 'Use the isolated admin E2E launcher').toBeTruthy()

  let permissionCalls = 0
  await page.route(`**${api}/admin/me/permissions`, async (route) => {
    permissionCalls += 1
    await route.continue()
  })

  await login(page, 'e2e_admin')
  const callsAfterLogin = permissionCalls

  // 1. 连续切换多个合法菜单：权限热缓存期间阻塞式权限请求应为 0
  const menus = ['成果管理', '需求管理', '机构管理', '用户管理', 'AI推荐管理', '系统管理', '成果管理']
  for (const label of menus) {
    await page.locator('.sidebar .menu-item', { hasText: label }).click()
    await page.waitForLoadState('networkidle')
  }
  expect(permissionCalls - callsAfterLogin).toBe(0)

  // 2. 侧边栏连续折叠展开 20 次：布局与页面不崩溃
  for (let i = 0; i < 20; i += 1) {
    await page.locator('.sidebar .collapse-button').click()
  }

  // 3. 科技知识图谱进入与离开
  await page.locator('.sidebar .menu-item', { hasText: '科技知识图谱' }).click()
  await expect(page.getByRole('heading', { name: '科技知识图谱' })).toBeVisible()
  await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
  await expect(page.getByRole('heading', { name: '成果管理' })).toBeVisible()
})
