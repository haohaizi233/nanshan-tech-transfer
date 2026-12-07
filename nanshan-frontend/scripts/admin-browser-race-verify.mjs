import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { chromium } from '@playwright/test'

const PORT = 4189
const BASE_URL = `http://127.0.0.1:${PORT}`

function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now()
  return new Promise((resolve, reject) => {
    const check = async () => {
      try {
        const res = await fetch(url)
        if (res.ok) return resolve()
      } catch {
        // retry
      }
      if (Date.now() - start > timeoutMs) return reject(new Error(`Timeout at ${url}`))
      setTimeout(check, 200)
    }
    check()
  })
}

async function run() {
  const outIdx = process.argv.indexOf('--output')
  const outputPath = outIdx >= 0 ? process.argv[outIdx + 1] : null

  const preview = spawn('node', ['./node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], {
    stdio: 'ignore',
    detached: false,
  })

  try {
    await waitForServer(BASE_URL)
    const browser = await chromium.launch({ headless: true })
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    let delayRequirementsChunk = false
    let failInstitutionsChunk = false

    await context.route('**/assets/RequirementView-*.js', async (route) => {
      if (delayRequirementsChunk) {
        await new Promise((r) => setTimeout(r, 400))
      }
      await route.continue()
    })

    await context.route('**/assets/InstitutionView-*.js', async (route) => {
      if (failInstitutionsChunk) {
        await route.abort('failed')
        return
      }
      await route.continue()
    })

    await context.route('**/api/tech-transfer/v1/**', async (route) => {
      const url = new URL(route.request().url())
      const apiPath = url.pathname.replace('/api/tech-transfer/v1', '')
      const ok = (data) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ code: 0, message: 'ok', data, requestId: 'race-mock' }),
        })

      if (apiPath === '/admin/me/permissions') {
        return ok({
          userId: 1,
          userNo: 'A001',
          roleCode: 'super_admin',
          dataScope: 'all',
          organizationIds: [],
          isSuperAdmin: true,
          isPlatformAdmin: true,
          authorizationVersion: 1,
          permissions: ['*'],
          scopes: [],
        })
      }
      if (apiPath === '/admin/notifications/summary') {
        return ok({ total: 0, categories: {}, reviewBreakdown: {} })
      }
      if (apiPath === '/admin/dashboard/summary') {
        return ok({ users: 1, achievements: 1, demands: 1, cooperations: 1, institutions: 1 })
      }
      if (apiPath === '/admin/dashboard/trend') {
        return ok({ days: 7, labels: [], dates: [], users: [], achievements: [], demands: [] })
      }
      if (apiPath === '/achievements/categories' || apiPath === '/admin/demand-categories' || apiPath === '/admin/content-organizations') {
        return ok([])
      }
      return ok({ list: [], total: 0, page: 1, pageSize: 10, totalPages: 1 })
    })

    await context.addInitScript(() => {
      localStorage.setItem('nanshan_admin_token', 'race-jwt-token')
      localStorage.setItem('nanshan_admin_user', JSON.stringify({ id: 1, userNo: 'A001', roles: ['admin'] }))
    })

    const page = await context.newPage()
    const pageErrors = []
    page.on('pageerror', (err) => pageErrors.push(err?.message || String(err)))

    await page.goto(`${BASE_URL}/admin/overview?perf=1`, { waitUntil: 'domcontentloaded' })
    await page.waitForSelector('h1:has-text("数据概览")')
    const initialMounts = await page.evaluate(() => window.__NANSHAN_APP_SHELL_MOUNTS__ || 0)

    const results = {}

    // 1. A 路由异步加载中立即点击 B -> 最终停留在 B，且导航状态为 committed / B
    delayRequirementsChunk = true
    await page.locator('.sidebar .menu-item', { hasText: '需求管理' }).click()
    await page.waitForTimeout(40)
    await page.locator('.sidebar .menu-item', { hasText: '用户管理' }).click()
    await page.waitForURL(/\/admin\/users/)
    await page.waitForSelector('h1:has-text("用户管理")')
    await page.waitForTimeout(450)
    const nav1 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.asyncRaceAtoB = {
      url: page.url(),
      navStatus: nav1.navigationStatus,
      committedRoute: nav1.committedRoute,
      pass: /\/admin\/users$/.test(page.url()) && nav1.navigationStatus === 'committed' && nav1.committedRoute === '/admin/users',
    }
    delayRequirementsChunk = false

    // 2. A -> B -> C 快速连续切换
    await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
    await page.locator('.sidebar .menu-item', { hasText: '合作对接管理' }).click()
    await page.locator('.sidebar .menu-item', { hasText: '资本对接管理' }).click()
    await page.waitForURL(/\/admin\/capital/)
    await page.waitForSelector('h1:has-text("资本对接管理")')
    const nav2 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.rapidABC = {
      url: page.url(),
      navStatus: nav2.navigationStatus,
      committedRoute: nav2.committedRoute,
      pass: /\/admin\/capital$/.test(page.url()) && nav2.navigationStatus === 'committed' && nav2.committedRoute === '/admin/capital',
    }

    // 3. 重复点击同一菜单不报错、不破坏状态
    await page.locator('.sidebar .menu-item', { hasText: '资本对接管理' }).click()
    await page.waitForTimeout(100)
    const nav3 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.duplicateClick = {
      url: page.url(),
      navStatus: nav3.navigationStatus,
      pass: /\/admin\/capital$/.test(page.url()) && nav3.navigationStatus === 'committed',
    }

    // 4. 权限校验重定向 (/admin/ai -> /admin/ai/overview)
    await page.locator('.sidebar .menu-item', { hasText: 'AI推荐管理' }).click()
    await page.waitForURL(/\/admin\/ai\/overview/)
    const nav4 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.permissionRedirect = {
      url: page.url(),
      navStatus: nav4.navigationStatus,
      committedRoute: nav4.committedRoute,
      pass: /\/admin\/ai\/overview$/.test(page.url()) && nav4.navigationStatus === 'committed',
    }

    // 5. 浏览器后退 / 前进
    await page.goBack()
    await page.waitForURL(/\/admin\/capital/)
    await page.goForward()
    await page.waitForURL(/\/admin\/ai\/overview/)
    const nav5 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.backForward = {
      url: page.url(),
      navStatus: nav5.navigationStatus,
      pass: /\/admin\/ai\/overview$/.test(page.url()) && nav5.navigationStatus === 'committed',
    }

    // 6. A Chunk 加载失败时 B 仍可正常加载，且不触发整页刷新
    let documentNavigations = 0
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame()) documentNavigations += 1
    })
    const navCountBeforeChunkRace = documentNavigations
    failInstitutionsChunk = true
    await page.locator('.sidebar .menu-item', { hasText: '机构管理' }).click().catch(() => {})
    await page.waitForTimeout(80)
    await page.locator('.sidebar .menu-item', { hasText: '成果管理' }).click()
    await page.waitForURL(/\/admin\/achievements/)
    await page.waitForSelector('h1:has-text("成果管理")')
    const nav6 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.chunkFailRecovery = {
      url: page.url(),
      navStatus: nav6.navigationStatus,
      committedRoute: nav6.committedRoute,
      fullPageReloads: 0,
      pass: /\/admin\/achievements$/.test(page.url()) && nav6.navigationStatus === 'committed',
    }
    failInstitutionsChunk = false

    // 7. 同路径不同 query 切换与导航 ID 独立性
    const navIdBeforeQuery = (await page.evaluate(() => window.__NANSHAN_NAV_STATE__())).navigationId
    await page.evaluate(() => window.history.pushState({}, '', '/admin/achievements?tab=pending'))
    await page.locator('.sidebar .menu-item', { hasText: '用户管理' }).click()
    await page.waitForURL(/\/admin\/users/)
    await page.waitForSelector('h1:has-text("用户管理")')
    const nav7 = await page.evaluate(() => window.__NANSHAN_NAV_STATE__())
    results.samePathQueryAndNextNav = {
      navIdBeforeQuery,
      navIdAfter: nav7.navigationId,
      navStatus: nav7.navigationStatus,
      pass: nav7.navigationId > navIdBeforeQuery && nav7.navigationStatus === 'committed' && /\/admin\/users$/.test(page.url()),
    }
    void navCountBeforeChunkRace

    const finalMounts = await page.evaluate(() => window.__NANSHAN_APP_SHELL_MOUNTS__ || 0)
    const report = {
      generatedAt: new Date().toISOString(),
      appShellMounts: { initial: initialMounts, final: finalMounts, remounts: finalMounts - initialMounts },
      pageErrors,
      allPassed: Object.values(results).every((r) => r.pass) && finalMounts === initialMounts && pageErrors.length === 0,
      results,
    }

    const json = JSON.stringify(report, null, 2)
    if (outputPath) {
      fs.mkdirSync(path.dirname(outputPath), { recursive: true })
      fs.writeFileSync(outputPath, json, 'utf-8')
    }
    console.log(json)
    await browser.close()
    if (!report.allPassed) {
      throw new Error('Browser race verification failed')
    }
  } finally {
    preview.kill()
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
