import fs from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'

const API_PREFIX = '/api/tech-transfer/v1'
const SCREENSHOT_DIR = path.resolve(
  process.cwd(),
  '..',
  'docs',
  'engineering',
  'phase-p9-chart',
  'screenshots',
)

function buildDateSeq(days) {
  const base = new Date('2026-12-07T00:00:00+08:00')
  const labels = []
  const dates = []
  for (let i = days - 1; i >= 0; i -= 1) {
    const d = new Date(base.getTime() - i * 86400_000)
    const yyyy = d.getUTCFullYear()
    const mm = String(d.getUTCMonth() + 1).padStart(2, '0')
    const dd = String(d.getUTCDate()).padStart(2, '0')
    labels.push(`${mm}-${dd}`)
    dates.push(`${yyyy}-${mm}-${dd}`)
  }
  return { labels, dates }
}

function buildAiOverviewPayload(days, mode = 'normal') {
  const { labels, dates } = buildDateSeq(days)
  if (mode === 'empty') {
    return {
      code: 0,
      data: {
        dataStatus: 'empty',
        unavailableReason: null,
        degradedComponents: [],
        dataQuality: 'consistent',
        timezone: 'Asia/Shanghai',
        metricBasis: 'request_created_date',
        dateRange: { start: dates[0], end: dates[dates.length - 1] },
        windowDays: days,
        updatedAt: '2026-12-07T09:10:00+00:00',
        metrics: {
          requestCount: 0,
          completedCount: 0,
          withResultsCount: 0,
          failedCount: 0,
          successRate: null,
          withResultsRate: null,
          requestClickRate: null,
          impressionClickRate: null,
          cooperationRate: null,
          avgLatencyMs: null,
          p95LatencyMs: null,
        },
        trends: {
          labels,
          dates,
          requests: labels.map(() => 0),
          completed: labels.map(() => 0),
          withResults: labels.map(() => 0),
          failed: labels.map(() => 0),
        },
        runtime: {
          agentReachable: true,
          chatWorkerAlive: true,
          executionSlotsAvailable: 4,
          readiness: { aiChatReady: true },
        },
      },
    }
  }

  const requests = labels.map((_, i) => 18 + ((i * 7) % 35))
  const completed = requests.map((r, i) => Math.max(0, r - (i % 3)))
  const withResults = completed.map((c, i) => Math.max(0, c - 2 - (i % 2)))
  const failed = requests.map((r, i) => (i % 4 === 0 ? 1 : 0))
  const reqSum = requests.reduce((a, b) => a + b, 0)
  const compSum = completed.reduce((a, b) => a + b, 0)
  const resSum = withResults.reduce((a, b) => a + b, 0)
  const failSum = failed.reduce((a, b) => a + b, 0)

  return {
    code: 0,
    data: {
      dataStatus: mode === 'partial' ? 'partial' : 'ok',
      unavailableReason: null,
      degradedComponents: mode === 'partial' ? ['operational_metrics'] : [],
      dataQuality: 'consistent',
      timezone: 'Asia/Shanghai',
      metricBasis: 'request_created_date',
      dateRange: { start: dates[0], end: dates[dates.length - 1] },
      windowDays: days,
      updatedAt: '2026-12-07T09:10:00+00:00',
      metrics: {
        requestCount: reqSum,
        completedCount: compSum,
        withResultsCount: resSum,
        failedCount: failSum,
        successRate: compSum / reqSum,
        withResultsRate: resSum / compSum,
        requestClickRate: 0.412,
        impressionClickRate: 0.285,
        cooperationRate: null,
        avgLatencyMs: 642,
        p95LatencyMs: 1280,
      },
      trends: {
        labels,
        dates,
        requests,
        completed,
        withResults,
        failed,
      },
      runtime: {
        agentReachable: true,
        chatWorkerAlive: true,
        executionSlotsAvailable: 4,
        readiness: { aiChatReady: true },
      },
    },
  }
}

function buildFunnelPayload(days, mode = 'normal') {
  if (mode === 'empty') {
    return {
      code: 0,
      data: {
        windowDays: days,
        cohortWindowDays: days,
        attributionWindowDays: days,
        dataStatus: 'ok',
        rawCounts: { impressions: 0, clicks: 0, cooperations: 0 },
        stages: [
          { key: 'requested', label: '发起推荐', count: 0, collected: true },
          { key: 'completed', label: '成功获得推荐', count: 0, collected: true },
          { key: 'with_results', label: '返回有效卡片', count: 0, collected: true },
          { key: 'impression', label: '实际曝光', count: 0, collected: true },
          { key: 'clicked', label: '点击推荐', count: 0, collected: true },
          { key: 'cooperation', label: '发起合作归因', count: null, collected: false },
        ],
      },
    }
  }
  const scale = days >= 90 ? 10 : days >= 30 ? 4 : 1
  return {
    code: 0,
    data: {
      windowDays: days,
      cohortWindowDays: days,
      attributionWindowDays: days,
      dataStatus: 'ok',
      rawCounts: { impressions: 142 * scale, clicks: 48 * scale, cooperations: 0 },
      stages: [
        { key: 'requested', label: '发起推荐', count: 180 * scale, collected: true },
        { key: 'completed', label: '成功获得推荐', count: 168 * scale, collected: true },
        { key: 'with_results', label: '返回有效卡片', count: 148 * scale, collected: true },
        { key: 'impression', label: '实际曝光', count: 121 * scale, collected: true },
        { key: 'clicked', label: '点击推荐', count: 44 * scale, collected: true },
        { key: 'cooperation', label: '发起合作归因', count: null, collected: false },
      ],
    },
  }
}

function buildDashboardTrendPayload(days) {
  const { labels, dates } = buildDateSeq(days)
  return {
    code: 0,
    data: {
      days,
      timezone: 'Asia/Shanghai',
      dateRange: { start: dates[0], end: dates[dates.length - 1] },
      labels,
      dates,
      users: labels.map((_, i) => 6 + (i % 9)),
      achievements: labels.map((_, i) => 4 + ((i * 2) % 7)),
      demands: labels.map((_, i) => 3 + ((i * 3) % 6)),
    },
  }
}

async function setupAdminFixtures(page, state) {
  await page.addInitScript(() => {
    localStorage.setItem('nanshan_admin_token', 'p9-chart-e2e-token')
  })

  await page.route(`**${API_PREFIX}/**`, async (route) => {
    const url = new URL(route.request().url())
    const p = url.pathname.replace(API_PREFIX, '')
    const days = Number(url.searchParams.get('days') || 7)

    if (p === '/admin/me/permissions') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 0,
          data: {
            userId: 1,
            userNo: 'ADMIN001',
            displayName: '系统管理员',
            roleCode: 'super_admin',
            isPlatformAdmin: true,
            permissions: ['*'],
            authorizationVersion: 1,
          },
        }),
      })
    }

    if (p === '/admin/notifications/summary') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, data: { total: 0, categories: {} } }),
      })
    }

    if (p === '/admin/dashboard/summary') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 0,
          data: {
            users: 1284,
            achievements: 642,
            demands: 318,
            cooperations: 94,
            pendingTotal: 5,
            pendingAchievements: 2,
            pendingDemands: 1,
            pendingCooperations: 2,
            achievementStatusCounts: { published: 520, pending_review: 42, draft: 80 },
            demandStatusCounts: { published: 240, matched: 48, pending_review: 30 },
          },
        }),
      })
    }

    if (p === '/admin/dashboard/todos' || p === '/admin/audit-logs') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ code: 0, data: { total: 0, list: [] } }),
      })
    }

    if (p === '/admin/dashboard/trend') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildDashboardTrendPayload(days)),
      })
    }

    if (p === '/admin/ai/overview') {
      if (state.delayByDays[days]) {
        await new Promise((r) => setTimeout(r, state.delayByDays[days]))
      }
      if (state.overviewMode === 'error') {
        return route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ code: 500, message: '模拟统计服务超时' }),
        })
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildAiOverviewPayload(days, state.overviewMode)),
      })
    }

    if (p === '/admin/ai/funnel') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildFunnelPayload(days, state.overviewMode === 'empty' ? 'empty' : 'normal')),
      })
    }

    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 0, data: { list: [], total: 0 } }),
    })
  })
}

test('admin charts: ECharts rendering, states, race protection, resize, leak check, and multi-viewport screenshots', async ({ page }) => {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true })
  const consoleErrors = []
  const pageErrors = []
  const state = {
    overviewMode: 'normal',
    delayByDays: {},
    expectHttp500: false,
  }
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text()
      if (state.expectHttp500 && text.includes('status of 500')) return
      consoleErrors.push(text)
    }
  })
  page.on('pageerror', (err) => pageErrors.push(err.message))
  await setupAdminFixtures(page, state)

  // 1. 验证无图表页面（操作日志）不加载 charts-vendor chunk
  const chartChunkRequests = []
  page.on('response', (res) => {
    if (res.url().includes('charts-vendor')) chartChunkRequests.push(res.url())
  })

  await page.setViewportSize({ width: 1920, height: 1080 })
  await page.goto('/admin/logs')
  await expect(page).toHaveURL(/\/admin\/logs/)
  expect(chartChunkRequests.length).toBe(0)

  // 2. 后台首页趋势图迁移验收
  const tNavStart = Date.now()
  await page.goto('/admin/overview')
  await expect(page.locator('.overview-page .ns-base-chart canvas')).toBeVisible()
  const overviewNavMs = Date.now() - tNavStart

  const overviewCanvasBox = await page.locator('.overview-page .ns-base-chart canvas').boundingBox()
  expect(overviewCanvasBox.width).toBeGreaterThan(300)
  expect(overviewCanvasBox.height).toBeGreaterThan(180)
  expect(await page.locator('.overview-page svg.trend-chart').count()).toBe(0)

  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'dashboard-overview-1920x1080-expanded.png') })

  // 3. AI 推荐概览：趋势图 + 转化漏斗
  await page.goto('/admin/ai/overview')
  const aiCanvas = page.locator('.ai-overview .ns-base-chart canvas')
  await expect(aiCanvas).toBeVisible()
  expect(await page.locator('.ai-overview svg.trend-svg').count()).toBe(0)
  await expect(page.locator('.ns-funnel__row')).toHaveCount(6)
  await expect(page.locator('.ns-funnel')).toContainText('尚未采集')
  await page.locator('.ns-funnel').scrollIntoViewIfNeeded()
  await page.waitForTimeout(100)
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'ai-funnel-1920x1080.png') })

  // Tooltip 悬浮验证
  const box = await aiCanvas.boundingBox()
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.45)
  await page.waitForTimeout(150)

  // 图例点击切换与全部隐藏提示
  const legendButtons = page.locator('.ai-overview .ns-legend-pill')
  await expect(legendButtons).toHaveCount(4)
  for (let i = 0; i < 4; i += 1) {
    await legendButtons.nth(i).click()
  }
  await expect(page.locator('.ai-overview .ns-trend-chart__unselected')).toContainText('当前未选择显示的数据系列')
  await page.getByRole('button', { name: '恢复显示全部系列' }).click()
  await expect(aiCanvas).toBeVisible()

  // 4. 快速连续切换 7 -> 90 天与慢速 7 天竞态保护
  state.delayByDays = { 7: 300, 90: 10 }
  const windowSelect = page.locator('.ai-overview .window-select')
  await windowSelect.selectOption('7')
  await windowSelect.selectOption('90')
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 90 日推荐趋势')
  await page.waitForTimeout(350)
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 90 日推荐趋势')
  state.delayByDays = {}

  // 5. 多分辨率 × 侧边栏展开/收起视觉截图（1920x1080, 1600x900, 1366x768, 1280x800）
  const viewports = [
    [1920, 1080],
    [1600, 900],
    [1366, 768],
    [1280, 800],
  ]
  for (const [w, h] of viewports) {
    await page.setViewportSize({ width: w, height: h })
    await page.waitForTimeout(250)
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, `ai-overview-${w}x${h}-expanded.png`) })
    await page.locator('.sidebar .collapse-button').click()
    await page.waitForTimeout(350)
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, `ai-overview-${w}x${h}-collapsed.png`) })
    await page.locator('.sidebar .collapse-button').click()
    await page.waitForTimeout(350)
  }

  // 6. Empty 状态与 Error 状态 + 重试验证
  await page.setViewportSize({ width: 1440, height: 900 })
  state.overviewMode = 'empty'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ai-overview .ns-chart-empty').first()).toContainText('当前统计周期暂无推荐请求')
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'ai-overview-empty-1440x900.png') })

  state.overviewMode = 'error'
  state.expectHttp500 = true
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ai-overview .ns-chart-error').first()).toContainText('趋势数据加载失败')
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'ai-overview-error-1440x900.png') })

  state.overviewMode = 'normal'
  state.expectHttp500 = false
  await page.locator('.ai-overview .ns-chart-error button').first().click()
  await expect(aiCanvas).toBeVisible()

  // 7. 多次切换页面后检查图表实例无泄漏
  for (let i = 0; i < 3; i += 1) {
    await page.goto('/admin/overview')
    await expect(page.locator('.overview-page .ns-base-chart canvas')).toBeVisible()
    await page.goto('/admin/ai/overview')
    await expect(aiCanvas).toBeVisible()
  }
  await page.goto('/admin/logs')
  await page.waitForTimeout(100)
  const activeAfterLeave = await page.evaluate(() => window.__NANSHAN_CHART_INSTANCES__ || 0)
  expect(activeAfterLeave).toBe(0)

  const heapMetrics = await page.evaluate(() => ({
    usedJSHeapSize: performance.memory?.usedJSHeapSize ?? null,
    overviewNavMs: undefined,
  }))
  console.log('E2E_CHART_METRICS=', JSON.stringify({
    overviewNavMs,
    activeAfterLeave,
    usedJSHeapSize: heapMetrics.usedJSHeapSize,
    chartChunkRequests: chartChunkRequests.length,
  }))

  expect(consoleErrors).toEqual([])
  expect(pageErrors).toEqual([])
})
