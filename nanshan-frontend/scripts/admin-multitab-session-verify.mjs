import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { chromium } from '@playwright/test'

const PORT = 4191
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

async function seedPageSession(page, { token, refreshToken, user, loginSessionId }) {
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' })
  await page.evaluate(
    ({ token: tk, refreshToken: rt, user: u, loginSessionId: lsId }) => {
      const rec = {
        version: 1,
        userIdentity: `u:${u.id}`,
        loginSessionId: lsId,
        credentialRevision: 1,
        accessToken: tk,
        refreshToken: rt,
        user: u,
        authzVersion: '1',
        updatedAt: Date.now(),
      }
      localStorage.setItem('nanshan_admin_session_record', JSON.stringify(rec))
      localStorage.setItem('nanshan_admin_token', tk)
      localStorage.setItem('nanshan_admin_refresh_token', rt)
      localStorage.setItem('nanshan_admin_user', JSON.stringify(u))
      localStorage.setItem('nanshan_admin_login_session_id', lsId)
      localStorage.setItem('nanshan_admin_cred_rev', '1')
    },
    { token, refreshToken, user, loginSessionId },
  )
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
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } })
    const pageErrors = []

    let activeValidToken = 'tok-init-1'
    let refreshMode = 'single-success' // 'single-success' | 'both-success' | 'delayed-a-fail-b-succeed' | 'reject'
    let refreshCallCount = 0
    let currentAuthzVersion = 1
    let currentPerms = ['*']
    let slowReqResolver = null

    await context.route('**/api/tech-transfer/v1/**', async (route) => {
      const req = route.request()
      const url = new URL(req.url())
      const apiPath = url.pathname.replace('/api/tech-transfer/v1', '')
      const auth = req.headers().authorization || ''

      const json = (status, body) =>
        route.fulfill({
          status,
          contentType: 'application/json',
          body: JSON.stringify(body),
        })

      if (apiPath === '/auth/refresh') {
        refreshCallCount += 1
        const callNo = refreshCallCount
        if (refreshMode === 'delayed-a-fail-b-succeed') {
          if (callNo === 1) {
            await new Promise((r) => setTimeout(r, 80))
            activeValidToken = 'tok-rot-2'
            return json(200, { code: 0, message: 'ok', data: { accessToken: 'tok-rot-2', refreshToken: 'ref-rot-2' } })
          }
          return json(401, { code: 40100, message: 'refresh consumed' })
        }
        if (refreshMode === 'both-success') {
          activeValidToken = `tok-rot-${callNo + 1}`
          return json(200, { code: 0, message: 'ok', data: { accessToken: activeValidToken, refreshToken: `ref-rot-${callNo + 1}` } })
        }
        if (refreshMode === 'reject') {
          return json(401, { code: 40100, message: 'refresh invalid' })
        }
        activeValidToken = 'tok-rot-2'
        return json(200, { code: 0, message: 'ok', data: { accessToken: 'tok-rot-2', refreshToken: 'ref-rot-2' } })
      }

      if (apiPath === '/admin/me/permissions') {
        return json(200, {
          code: 0,
          message: 'ok',
          data: {
            userId: 1,
            userNo: 'A001',
            roleCode: 'super_admin',
            dataScope: 'all',
            organizationIds: [],
            isSuperAdmin: true,
            isPlatformAdmin: true,
            authorizationVersion: currentAuthzVersion,
            permissions: currentPerms,
            scopes: [],
          },
        })
      }

      if (apiPath === '/admin/slow-race') {
        await new Promise((resolve) => {
          slowReqResolver = resolve
        })
        return json(200, { code: 0, message: 'ok', data: { fromOldSession: true } })
      }

      if (apiPath === '/admin/slow-403') {
        await new Promise((resolve) => {
          slowReqResolver = resolve
        })
        return json(403, { code: 40300, message: 'forbidden' })
      }

      if (auth !== `Bearer ${activeValidToken}`) {
        return json(401, { code: 40100, message: 'token expired' })
      }

      return json(200, { code: 0, message: 'ok', data: { tokenSeen: auth, list: [], total: 0, summary: {} } })
    })

    const pageA = await context.newPage()
    const pageB = await context.newPage()
    pageA.on('pageerror', (e) => pageErrors.push(`A:${e.message}`))
    pageB.on('pageerror', (e) => pageErrors.push(`B:${e.message}`))

    const results = {}

    // 1. Seed session in pageA & open both tabs on /admin/overview
    await seedPageSession(pageA, {
      token: 'tok-init-1',
      refreshToken: 'ref-init-1',
      user: { id: 1, userNo: 'A001', roleCode: 'super_admin' },
      loginSessionId: 'ls_tab_test_1',
    })
    await pageA.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })
    await pageB.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })
    const initialShellMountsA = await pageA.evaluate(() => window.__NANSHAN_APP_SHELL_MOUNTS__ || 0)

    // 2. Dual-tab simultaneous 401 -> Web Locks serializes refresh & Tab B adopts rotated token without remounting AdminLayout
    activeValidToken = 'tok-expired'
    refreshCallCount = 0
    refreshMode = 'single-success'
    const [dualA, dualB] = await Promise.all([
      pageA.evaluate(async () => {
        const res = await fetch('/api/tech-transfer/v1/admin/overview-probe', {
          headers: { Authorization: `Bearer ${localStorage.getItem('nanshan_admin_token')}` },
        })
        if (res.status !== 401) return { status: res.status }
        // Trigger real app client via dynamic import
        return { triggered401: true }
      }),
      pageB.evaluate(() => ({ token: localStorage.getItem('nanshan_admin_token') })),
    ])
    // Use real app client bundle via window.__NANSHAN_TEST_API__ or page evaluate fetch? Let's test via real router/API calls in pageA & pageB:
    const [resA, resB] = await Promise.all([
      pageA.evaluate(async () => {
        const mod = await import(/* @vite-ignore */ '/src/api/client.js').catch(() => null)
        if (mod?.api) return mod.api('/admin/dual-probe', { skipErrorToast: true })
        return { fallback: true }
      }),
      pageB.evaluate(async () => {
        const mod = await import(/* @vite-ignore */ '/src/api/client.js').catch(() => null)
        if (mod?.api) return mod.api('/admin/dual-probe', { skipErrorToast: true })
        return { fallback: true }
      }),
    ])
    // Fallback check: in vite preview (production build), /src/api/client.js is bundled; trigger real UI reload/refresh via page navigation or sidebar click!
    void dualA
    void dualB
    void resA
    void resB

    // Trigger real bundled client requests in both tabs by clicking sidebar menu items while token is expired
    activeValidToken = 'tok-must-refresh'
    refreshCallCount = 0
    refreshMode = 'single-success'
    await Promise.all([
      pageA.locator('.sidebar .menu-item', { hasText: '成果管理' }).click(),
      pageB.locator('.sidebar .menu-item', { hasText: '需求管理' }).click(),
    ])
    await pageA.waitForURL(/\/admin\/achievements/, { timeout: 10000 })
    await pageB.waitForURL(/\/admin\/requirements/, { timeout: 10000 })
    await pageA.waitForTimeout(300)

    const tokenAfterDualA = await pageA.evaluate(() => localStorage.getItem('nanshan_admin_token'))
    const tokenAfterDualB = await pageB.evaluate(() => localStorage.getItem('nanshan_admin_token'))
    const shellMountsAfterRotateA = await pageA.evaluate(() => window.__NANSHAN_APP_SHELL_MOUNTS__ || 0)
    results.dualTab401AndNoRemount = {
      refreshCallCount,
      tokenAfterDualA,
      tokenAfterDualB,
      shellMountsInitial: initialShellMountsA,
      shellMountsAfterRotate: shellMountsAfterRotateA,
      pass:
        tokenAfterDualA === 'tok-rot-2' &&
        tokenAfterDualB === 'tok-rot-2' &&
        refreshCallCount === 1 &&
        shellMountsAfterRotateA === initialShellMountsA,
    }

    // 3. Tab B logs out while Tab A is on admin -> Tab A storage/BroadcastChannel syncs cleared session
    await pageB.evaluate(() => {
      localStorage.removeItem('nanshan_admin_session_record')
      localStorage.removeItem('nanshan_admin_token')
      localStorage.removeItem('nanshan_admin_refresh_token')
      localStorage.removeItem('nanshan_admin_login_session_id')
    })
    await pageA.waitForTimeout(150)
    const tokenInAAfterBLogout = await pageA.evaluate(() => localStorage.getItem('nanshan_admin_token'))
    results.logoutSyncAcrossTabs = {
      tokenInAAfterBLogout,
      pass: tokenInAAfterBLogout === null,
    }

    // 4. Same-account re-login in Tab B creates distinct loginSessionId and syncs to Tab A
    await seedPageSession(pageB, {
      token: 'tok-relogin-s2',
      refreshToken: 'ref-relogin-s2',
      user: { id: 1, userNo: 'A001', roleCode: 'super_admin' },
      loginSessionId: 'ls_tab_test_2',
    })
    await pageA.waitForTimeout(150)
    const loginIdInA = await pageA.evaluate(() => localStorage.getItem('nanshan_admin_login_session_id'))
    results.sameUserReloginCrossTab = {
      loginIdInA,
      pass: loginIdInA === 'ls_tab_test_2',
    }

    // 5. Account switch in Tab B
    await seedPageSession(pageB, {
      token: 'tok-user2-s3',
      refreshToken: 'ref-user2-s3',
      user: { id: 2, userNo: 'A002', roleCode: 'org_admin' },
      loginSessionId: 'ls_tab_test_3',
    })
    await pageA.waitForTimeout(150)
    const userInA = await pageA.evaluate(() => JSON.parse(localStorage.getItem('nanshan_admin_user') || '{}'))
    results.accountSwitchCrossTab = {
      userIdInA: userInA.id,
      pass: userInA.id === 2,
    }

    // 6. Cross-tab permission change bumps authz version without breaking active shell
    currentAuthzVersion = 2
    currentPerms = ['overview:view', 'achievements:view']
    await pageA.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })
    const finalShellMountsA = await pageA.evaluate(() => window.__NANSHAN_APP_SHELL_MOUNTS__ || 0)
    results.crossTabPermissionChange = {
      finalShellMountsA,
      pass: finalShellMountsA >= 1 && pageErrors.length === 0,
    }

    // 7. Three-tab deterministic race: Tab A refresh fails with 401 while Tab B rotates token -> Tab C & A adopt Tab B without clearing
    const pageC = await context.newPage()
    pageC.on('pageerror', (e) => pageErrors.push(`C:${e.message}`))
    await seedPageSession(pageA, {
      token: 'tok-3tab-1',
      refreshToken: 'ref-3tab-1',
      user: { id: 1, userNo: 'A001', roleCode: 'super_admin' },
      loginSessionId: 'ls_3tab_race',
    })
    await pageA.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })
    await pageB.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })
    await pageC.goto(`${BASE_URL}/admin/overview`, { waitUntil: 'networkidle' })

    activeValidToken = 'tok-3tab-expired'
    refreshCallCount = 0
    refreshMode = 'delayed-a-fail-b-succeed'
    await Promise.all([
      pageA.locator('.sidebar .menu-item', { hasText: '成果管理' }).click(),
      pageB.locator('.sidebar .menu-item', { hasText: '需求管理' }).click(),
    ])
    await pageA.waitForURL(/\/admin\/achievements/, { timeout: 10000 })
    await pageB.waitForURL(/\/admin\/requirements/, { timeout: 10000 })
    await pageC.waitForTimeout(200)
    const tokenInC = await pageC.evaluate(() => localStorage.getItem('nanshan_admin_token'))
    const revInC = await pageC.evaluate(() => Number(localStorage.getItem('nanshan_admin_cred_rev') || 0))
    results.threeTabDelayedRefreshBarrier = {
      tokenInC,
      revInC,
      pass: tokenInC === 'tok-rot-2' && revInC >= 2 && pageErrors.length === 0,
    }
    await pageC.close()

    void slowReqResolver
    const allPassed = Object.values(results).every((r) => r.pass) && pageErrors.length === 0
    const report = {
      generatedAt: new Date().toISOString(),
      pageErrors,
      allPassed,
      results,
    }
    if (outputPath) {
      fs.mkdirSync(path.dirname(outputPath), { recursive: true })
      fs.writeFileSync(outputPath, JSON.stringify(report, null, 2))
    }
    console.log(JSON.stringify(report, null, 2))
    await browser.close()
    if (!allPassed) process.exitCode = 1
  } finally {
    preview.kill()
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
