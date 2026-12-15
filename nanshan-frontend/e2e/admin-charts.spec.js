import fs from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'

const API_PREFIX = '/api/tech-transfer/v1'
const SCREENSHOT_DIR = path.resolve(
  process.cwd(),
  '..',
  'docs',
  'engineering',
  'phase-p9-chart-r1',
  'screenshots',
)

function buildDateSeq(days) {
  const base = new Date('2026-12-07T12:00:00+08:00')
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
        dataQualityIssues: [],
        timezone: 'Asia/Shanghai',
        metricBasis: 'recommendation_created_date',
        latencyBasis: 'completed_at_minus_created_at',
        cooperationCollected: true,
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
          chatWorkerHeartbeatFresh: true,
          executionSlotsAvailable: 4,
          oldestQueuedTaskAgeSeconds: 0,
          oldestRunningTaskAgeSeconds: 0,
          evaluationWorkerAlive: 'not_configured',
          readiness: { aiChatReady: true },
        },
      },
    }
  }

  const requests = labels.map((_, i) => 18 + ((i * 7) % 35))
  const failed = requests.map((_, i) => (i % 4 === 0 ? 1 : 0))
  const completed = requests.map((r, i) => Math.max(0, r - failed[i] - (i % 2)))
  const withResults = completed.map((c, i) => Math.max(0, c - 2 - (i % 2)))

  if (mode === 'partial' && requests.length >= 4) {
    // 明确构造 null 缺失点与 0 值点，用于 Tooltip 区分 0 与 暂无数据，同时保持有效统计不变量
    completed[3] = null
    withResults[3] = null
    failed[2] = 0
  }

  const sumValid = (arr) => arr.reduce((a, b) => a + (typeof b === 'number' ? b : 0), 0)
  const reqSum = sumValid(requests)
  const compSum = sumValid(completed)
  const resSum = sumValid(withResults)
  const failSum = sumValid(failed)

  const runtime = mode === 'runtime_unknown'
    ? {
        agentReachable: null,
        chatWorkerAlive: null,
        chatWorkerHeartbeatFresh: null,
        executionSlotsAvailable: null,
        oldestQueuedTaskAgeSeconds: null,
        oldestRunningTaskAgeSeconds: null,
        evaluationWorkerAlive: 'unknown',
        readiness: { aiChatReady: null },
      }
    : {
        agentReachable: true,
        chatWorkerAlive: true,
        chatWorkerHeartbeatFresh: true,
        executionSlotsAvailable: 4,
        oldestQueuedTaskAgeSeconds: 0,
        oldestRunningTaskAgeSeconds: 0,
        evaluationWorkerAlive: 'not_configured',
        readiness: { aiChatReady: true },
      }

  return {
    code: 0,
    data: {
      dataStatus: mode === 'partial' ? 'partial' : 'ok',
      unavailableReason: null,
      degradedComponents: mode === 'partial' ? ['operational_metrics'] : [],
      cohortSource: 'complete',
      dataQuality: mode === 'abnormal_kpi' ? 'inconsistent' : 'consistent',
      dataQualityIssues: mode === 'abnormal_kpi' ? ['completed_lt_with_results'] : [],
      timezone: 'Asia/Shanghai',
      metricBasis: 'recommendation_created_date',
      latencyBasis: 'request_completion',
      latencyDataStatus: 'ok',
      exactLatencySampleCount: compSum,
      estimatedLatencySampleCount: 0,
      impressionCollected: true,
      clickCollected: true,
      cooperationCollected: true,
      liveCollectionEnabled: true,
      collectionHealth: { impression: 'observed', click: 'observed', cooperation: 'observed' },
      dateRange: { start: dates[0], end: dates[dates.length - 1] },
      windowDays: days,
      updatedAt: '2026-12-07T09:10:00+00:00',
      metrics: (() => {
        if (mode === 'abnormal_kpi') {
          return {
            requestCount: 100,
            completedCount: 120,
            withResultsCount: 136,
            failedCount: 0,
            exposedCount: 50,
            clickedCount: null,
            cooperationCount: 0,
            successRate: 1.2,
            withResultsRate: 1.131,
            requestClickRate: null,
            exposedRequestClickRate: 0,
            impressionClickRate: null,
            cooperationRate: -0.05,
            avgLatencyMs: 642,
            p95LatencyMs: 1280,
          }
        }
        if (mode === 'missing_denominator') {
          return {
            requestCount: null,
            completedCount: 65,
            withResultsCount: 50,
            failedCount: 0,
            exposedCount: 40,
            clickedCount: 10,
            cooperationCount: 2,
            successRate: 0.65,
            withResultsRate: 0.95, // 50 / 65 != 0.95 (rate mismatch)
            requestClickRate: 0.1,
            exposedRequestClickRate: 0.25,
            impressionClickRate: null,
            cooperationRate: 0.02,
            avgLatencyMs: 642,
            p95LatencyMs: 1280,
          }
        }
        const exposedCount = Math.max(1, Math.floor(resSum * 0.8))
        const clickedCount = Math.max(0, Math.floor(exposedCount * 0.4))
        const cooperationCount = Math.max(0, Math.floor(clickedCount * 0.2))
        return {
          requestCount: reqSum,
          completedCount: compSum,
          withResultsCount: resSum,
          failedCount: failSum,
          exposedCount,
          clickedCount,
          cooperationCount,
          successRate: compSum / reqSum,
          withResultsRate: resSum / compSum,
          requestClickRate: clickedCount / reqSum,
          exposedRequestClickRate: clickedCount / exposedCount,
          impressionClickRate: null,
          cooperationRate: cooperationCount / reqSum,
          avgLatencyMs: 642,
          p95LatencyMs: 1280,
        }
      })(),
      metricDefinitions: mode === 'missing_denominator'
        ? {
            successRate: { basis: 'strict_cohort', numerator: 65, denominator: null },
            withResultsRate: { basis: 'completed_cohort', numerator: 50, denominator: 65 },
          }
        : undefined,
      trends: {
        labels,
        dates,
        requests,
        completed,
        withResults,
        failed,
      },
      runtime,
    },
  }
}

function buildFunnelPayload(days, mode = 'normal') {
  const { dates } = buildDateSeq(days)
  if (mode === 'empty') {
    return {
      code: 0,
      data: {
        windowDays: days,
        cohortWindowDays: days,
        attributionWindowDays: days,
        timezone: 'Asia/Shanghai',
        dateRange: { start: dates[0], end: dates[dates.length - 1] },
        updatedAt: '2026-12-07T09:10:00+00:00',
        dataStatus: 'empty',
        dataQuality: 'consistent',
        cooperationCollected: true,
        rawCounts: { impressions: 0, clicks: 0, cooperations: 0 },
        stages: [
          { key: 'requested', label: '发起推荐', count: 0, collected: true },
          { key: 'completed', label: '成功获得推荐', count: 0, collected: true },
          { key: 'with_results', label: '返回有效卡片', count: 0, collected: true },
          { key: 'impression', label: '实际曝光', count: 0, collected: true },
          { key: 'clicked', label: '点击推荐', count: 0, collected: true },
          { key: 'cooperation', label: '发起合作归因', count: 0, collected: true },
        ],
      },
    }
  }
  const scale = days >= 90 ? 10 : days >= 30 ? 4 : 1
  const coopCollected = mode !== 'uncollected'
  return {
    code: 0,
    data: {
      windowDays: days,
      cohortWindowDays: days,
      attributionWindowDays: days,
      timezone: 'Asia/Shanghai',
      dateRange: { start: dates[0], end: dates[dates.length - 1] },
      updatedAt: '2026-12-07T09:10:00+00:00',
      dataStatus: coopCollected ? 'ok' : 'partial',
      dataQuality: 'consistent',
      cooperationCollected: coopCollected,
      rawCounts: { impressions: 142 * scale, clicks: 48 * scale, cooperations: coopCollected ? 12 * scale : null },
      stages: [
        { key: 'requested', label: '发起推荐', count: 180 * scale, collected: true },
        { key: 'completed', label: '成功获得推荐', count: 168 * scale, collected: true },
        { key: 'with_results', label: '返回有效卡片', count: 148 * scale, collected: true },
        { key: 'impression', label: '实际曝光', count: 121 * scale, collected: true },
        { key: 'clicked', label: '点击推荐', count: 44 * scale, collected: true },
        { key: 'cooperation', label: '发起合作归因', count: coopCollected ? 11 * scale : null, collected: coopCollected },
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

function summarizeSamples(samples) {
  const sorted = [...samples].sort((a, b) => a - b)
  const p50 = sorted[Math.floor((sorted.length - 1) * 0.5)]
  const p95 = sorted[Math.min(sorted.length - 1, Math.ceil(sorted.length * 0.95) - 1)]
  const max = sorted[sorted.length - 1]
  return { n: sorted.length, p50, p95, max }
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
      if (state.overviewGates && state.overviewGates[days]) {
        await state.overviewGates[days].promise
      } else if (state.delayByDays[days]) {
        await new Promise((r) => setTimeout(r, state.delayByDays[days]))
      }
      if (state.overviewMode === 'unavailable_200') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 0,
            data: {
              dataStatus: 'unavailable',
              unavailableReason: 'query_failed',
              dataQuality: 'unavailable',
              windowDays: days,
              dateRange: { start: '2026-12-01', end: '2026-12-07' },
              updatedAt: null,
              metrics: { requestCount: null },
              trends: { labels: [], dates: [], requests: [], completed: [], withResults: [], failed: [] },
              runtime: {},
            },
          }),
        })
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
      if (state.funnelGates && state.funnelGates[days]) {
        await state.funnelGates[days].promise
      } else if (state.funnelDelayMs) {
        await new Promise((r) => setTimeout(r, state.funnelDelayMs))
      }
      if (state.funnelMode === 'error') {
        return route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ code: 500, message: '模拟漏斗服务异常' }),
        })
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildFunnelPayload(days, state.funnelMode)),
      })
    }

    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 0, data: { list: [], total: 0 } }),
    })
  })
}

function makeGate() {
  let resolve
  const promise = new Promise((r) => {
    resolve = r
  })
  return { promise, resolve }
}

test('admin charts R1: Tooltip DOM, 3-way race, D4 partial failure, 20x SPA leak, 90d dataZoom, state machine, screenshots & perf', async ({ page }) => {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true })
  const consoleErrors = []
  const pageErrors = []
  const state = {
    overviewMode: 'normal',
    funnelMode: 'normal',
    delayByDays: {},
    funnelDelayMs: 0,
    overviewGates: null,
    funnelGates: null,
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

  const chartChunkRequests = []
  page.on('response', (res) => {
    if (res.url().includes('charts-vendor')) chartChunkRequests.push(res.url())
  })

  // 1. 无图表路由不加载 charts-vendor
  await page.setViewportSize({ width: 1920, height: 1080 })
  await page.goto('/admin/logs')
  await expect(page).toHaveURL(/\/admin\/logs/)
  expect(chartChunkRequests.length).toBe(0)

  // 2. 首次进入 AI 推荐概览：骨架屏加载态（不闪现 0 值 Empty）-> 正常 7 天
  const initGate = makeGate()
  state.overviewGates = { 7: initGate }
  await page.goto('/admin/ai/overview')
  await expect(page.locator('.ai-overview .ns-chart-skeleton').first()).toBeVisible()
  expect(await page.locator('.ai-overview .ns-chart-empty').count()).toBe(0)
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01-initial-loading.png') })
  initGate.resolve()
  state.overviewGates = null

  const aiCanvas = page.locator('.ai-overview .ns-base-chart canvas')
  await expect(aiCanvas).toBeVisible()
  await page.waitForTimeout(150)
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02-normal-7d.png') })

  // 3. I1: 真实 Tooltip 内容与边缘定位验证（含 partial 模式下 0 vs 暂无数据）
  state.overviewMode = 'partial'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ai-overview .ns-trend-chart__notice')).toBeVisible()
  await page.waitForTimeout(150)
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05-partial-missing.png') })

  const hoverPoint = await page.evaluate(() => {
    const host = document.querySelector('.ai-overview .ns-base-chart')
    const chart = host?.__nanshanChart__
    const rect = host.getBoundingClientRect()
    const px = chart.convertToPixel({ seriesIndex: 0 }, [3, 39])
    return { x: rect.left + px[0], y: rect.top + px[1], rect }
  })
  await page.mouse.move(hoverPoint.x, hoverPoint.y, { steps: 5 })
  const tooltipEl = page.locator('.ai-overview .ns-base-chart > div').filter({ hasText: '2026-12-04' }).first()
  await expect(tooltipEl).toBeVisible()
  await expect(tooltipEl).toContainText('2026-12-04')
  await expect(tooltipEl).toContainText('总请求')
  await expect(tooltipEl).toContainText('39 次')
  await expect(tooltipEl).toContainText('执行完成')
  await expect(tooltipEl).toContainText('暂无数据')
  const tipBox = await tooltipEl.boundingBox()
  expect(tipBox.x).toBeGreaterThanOrEqual(hoverPoint.rect.left - 2)
  expect(tipBox.x + tipBox.width).toBeLessThanOrEqual(hoverPoint.rect.right + 2)
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04-tooltip-hover.png') })

  state.overviewMode = 'normal'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ai-overview .ns-trend-chart__notice')).toHaveCount(0)

  // 4. I2: 真正 3 路竞态 7 -> 30 -> 90（控制响应顺序：90 先回、30 次之、7 最后）
  const windowSelect = page.locator('.ai-overview .window-select')
  // 先切换到 30d 确保 7d 并非当前已选中窗口
  await windowSelect.selectOption('30')
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 30 日推荐趋势')

  state.overviewGates = { 7: makeGate(), 30: makeGate(), 90: makeGate() }
  state.funnelGates = { 7: makeGate(), 30: makeGate(), 90: makeGate() }
  await windowSelect.selectOption('7')
  await windowSelect.selectOption('30')
  await windowSelect.selectOption('90')
  // 90 先返回
  state.overviewGates[90].resolve()
  state.funnelGates[90].resolve()
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 90 日推荐趋势')
  await expect(page.locator('.ai-overview .kpi-value').first()).toContainText('2,880')
  await expect(page.locator('.ns-funnel__stage-count').first()).toContainText('1,800 次')
  // 30 与 7 随后返回，绝不能覆盖 90 天结果
  state.overviewGates[30].resolve()
  state.funnelGates[30].resolve()
  state.overviewGates[7].resolve()
  state.funnelGates[7].resolve()
  await page.waitForTimeout(100)
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 90 日推荐趋势')
  await expect(page.locator('.ai-overview .kpi-value').first()).toContainText('2,880')
  await expect(page.locator('.ns-funnel__stage-count').first()).toContainText('1,800 次')
  state.overviewGates = null
  state.funnelGates = null

  // 5. G1 & G2: 90 天真实鼠标拖动 dataZoom 滑块（左手柄、右手柄、选区平移）、图例保持缩放与 Tooltip 验证
  await aiCanvas.scrollIntoViewIfNeeded()
  await page.waitForTimeout(100)
  const sliderGeom = await page.evaluate(() => {
    const host = document.querySelector('.ai-overview .ns-base-chart')
    const chart = host?.__nanshanChart__
    const rect = host.getBoundingClientRect()
    const sliderView = chart._componentsViews.find((v) => v.type === 'dataZoom.slider')
    const h0 = sliderView?._displayables?.handles?.[0]
    const h1 = sliderView?._displayables?.handles?.[1]
    const b0 = h0?.getBoundingRect?.()
    const b1 = h1?.getBoundingRect?.()
    const p0 = h0 && b0 ? h0.transformCoordToGlobal(b0.x + b0.width / 2, b0.y + b0.height / 2) : null
    const p1 = h1 && b1 ? h1.transformCoordToGlobal(b1.x + b1.width / 2, b1.y + b1.height / 2) : null
    return {
      sliderY: rect.top + (p0 ? p0[1] : rect.height - 15),
      trackLeft: rect.left + (p0 ? p0[0] : chart.convertToPixel({ xAxisIndex: 0 }, 0)),
      trackRight: rect.left + (p1 ? p1[0] : chart.convertToPixel({ xAxisIndex: 0 }, 89)),
    }
  })
  const { sliderY, trackLeft, trackRight } = sliderGeom
  const trackWidth = trackRight - trackLeft

  // 拖动左侧手柄至 ~20%
  await page.mouse.move(trackLeft, sliderY)
  await page.mouse.down()
  await page.mouse.move(trackLeft + trackWidth * 0.2, sliderY, { steps: 10 })
  await page.mouse.up()
  await page.waitForTimeout(120)

  // 拖动右侧手柄至 ~65%
  await page.mouse.move(trackRight, sliderY)
  await page.mouse.down()
  await page.mouse.move(trackLeft + trackWidth * 0.65, sliderY, { steps: 10 })
  await page.mouse.up()
  await page.waitForTimeout(120)

  const zoomAfterMouseDrag = await page.evaluate(() => {
    const chart = document.querySelector('.ai-overview .ns-base-chart')?.__nanshanChart__
    return chart.getOption().dataZoom[0]
  })
  expect(zoomAfterMouseDrag.start).toBeGreaterThan(10)
  expect(zoomAfterMouseDrag.start).toBeLessThan(35)
  expect(zoomAfterMouseDrag.end).toBeGreaterThan(50)
  expect(zoomAfterMouseDrag.end).toBeLessThan(85)

  // 平移选区中段
  const midX = trackLeft + trackWidth * ((zoomAfterMouseDrag.start + zoomAfterMouseDrag.end) / 200)
  await page.mouse.move(midX, sliderY)
  await page.mouse.down()
  await page.mouse.move(midX + trackWidth * 0.1, sliderY, { steps: 8 })
  await page.mouse.up()
  await page.waitForTimeout(120)

  const zoomAfterPan = await page.evaluate(() => {
    const chart = document.querySelector('.ai-overview .ns-base-chart')?.__nanshanChart__
    return chart.getOption().dataZoom[0]
  })
  expect(zoomAfterPan.start).toBeGreaterThan(zoomAfterMouseDrag.start)
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03-zoomed-90d.png') })

  // 切换图例后 dataZoom 仍保持缩放区间不重置
  await page.locator('.ai-overview .ns-legend-pill').nth(3).click()
  await page.waitForTimeout(80)
  const zoomAfterLegend = await page.evaluate(() => {
    const chart = document.querySelector('.ai-overview .ns-base-chart')?.__nanshanChart__
    return chart.getOption().dataZoom[0]
  })
  expect(Math.round(zoomAfterLegend.start)).toBe(Math.round(zoomAfterPan.start))
  expect(Math.round(zoomAfterLegend.end)).toBe(Math.round(zoomAfterPan.end))
  await page.locator('.ai-overview .ns-legend-pill').nth(3).click()

  // 恢复全量范围
  await page.evaluate(() => {
    const chart = document.querySelector('.ai-overview .ns-base-chart')?.__nanshanChart__
    chart.dispatchAction({ type: 'dataZoom', start: 0, end: 100 })
  })

  // 切回 7 天继续后续状态机与异常 KPI 测试
  await windowSelect.selectOption('7')
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 7 日推荐趋势')

  // 5b. G3: 异常 KPI 比例测试（120%、113.1%、-5%、null、真实 0.0%）
  state.overviewMode = 'abnormal_kpi'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('[data-kpi="successRate"] .kpi-value')).toContainText('数据异常')
  await expect(page.locator('[data-kpi="withResultsRate"] .kpi-value')).toContainText('数据异常')
  await expect(page.locator('[data-kpi="cooperationRate"] .kpi-value')).toContainText('数据异常')
  await expect(page.locator('[data-kpi="requestClickRate"] .kpi-value')).toContainText('暂无数据')
  await expect(page.locator('[data-kpi="requestClickRate"] .kpi-sub')).toContainText('0.0%')
  expect(await page.locator('.ai-overview').innerText()).not.toContain('113.1%')

  state.overviewMode = 'normal'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('[data-kpi="successRate"] .kpi-value')).not.toContainText('数据异常')

  // 5c. G4: 7d -> 90d 趋势失败(500) + 漏斗成功(90d)，以及 HTTP 200 unavailable 刷新不覆盖旧数据
  state.overviewMode = 'error'
  state.expectHttp500 = true
  await windowSelect.selectOption('90')
  await expect(page.locator('.ai-overview .ns-trend-chart .ns-chart-error')).toContainText('刷新失败，当前展示上次成功数据')
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 7 日推荐趋势')
  await expect(page.locator('.ns-funnel__stage-count').first()).toContainText('1,800 次')

  state.overviewMode = 'unavailable_200'
  state.expectHttp500 = false
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ai-overview .ns-trend-chart .ns-chart-error')).toContainText('推荐统计查询失败')
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 7 日推荐趋势')
  await expect(aiCanvas).toBeVisible()

  state.overviewMode = 'normal'
  await windowSelect.selectOption('7')
  await expect(page.locator('.ai-overview .ns-chart-panel__title').first()).toContainText('近 7 日推荐趋势')

  // 6. D4 & I5: 独立请求失败、Stale 刷新失败保留旧数据、Empty、Funnel 未采集与 Runtime 未检测
  state.funnelMode = 'uncollected'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ns-funnel')).toContainText('尚未采集')
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '08-funnel-uncollected.png') })

  state.funnelMode = 'normal'
  state.overviewMode = 'runtime_unknown'
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('[data-runtime-key="agentReachable"]')).toContainText('未检测')
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09-runtime-unknown.png') })

  // Stale 刷新失败（保留旧趋势数据并显示 compact stale banner，同时漏斗独立成功）
  state.overviewMode = 'error'
  state.expectHttp500 = true
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.locator('.ai-overview .ns-trend-chart .ns-chart-error')).toContainText('刷新失败，当前展示上次成功数据')
  await expect(aiCanvas).toBeVisible()
  await expect(page.locator('.ns-funnel__stage-count').first()).toContainText('180 次')
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07-stale-refresh-error.png') })

  // 首次查询即失败（硬错误）-> Retry 恢复
  state.overviewMode = 'error'
  await page.goto('/admin/ai/overview')
  await expect(page.locator('.ai-overview .ns-chart-error').first()).toContainText('趋势数据加载失败')
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06-query-error.png') })

  state.overviewMode = 'normal'
  state.expectHttp500 = false
  await page.locator('.ai-overview .ns-chart-error button').first().click()
  await expect(aiCanvas).toBeVisible()

  // 首次 HTTP 200 unavailable 不得写入“上次成功数据”并应允许重试恢复
  state.overviewMode = 'unavailable_200'
  await page.goto('/admin/ai/overview')
  await expect(page.locator('.ai-overview .error-banner')).toContainText('推荐统计查询失败')
  await expect(page.locator('.ai-overview .ns-trend-chart .ns-chart-error')).not.toContainText('上次成功数据')
  state.overviewMode = 'normal'
  await page.locator('.ai-overview .error-banner button').click()
  await expect(aiCanvas).toBeVisible()

  // 缺失分母(0.65 / null) 与分子分母不匹配(50/65 != 0.95) 均显示数据异常，不得显示 65.0%
  state.overviewMode = 'missing_denominator'
  await page.locator('.ai-overview .toolbar-actions .primary-btn').click()
  await expect(page.locator('[data-kpi="successRate"] .kpi-value')).toContainText('数据异常')
  await expect(page.locator('[data-kpi="withResultsRate"] .kpi-value')).toContainText('数据异常')
  state.overviewMode = 'normal'
  await page.locator('.ai-overview .toolbar-actions .primary-btn').click()
  await expect(page.locator('[data-kpi="successRate"] .kpi-value')).not.toContainText('数据异常')

  // 7. I6: 4 种分辨率 × 侧边栏展开/收起视觉截图
  const viewports = [
    [1920, 1080],
    [1600, 900],
    [1366, 768],
    [1280, 800],
  ]
  for (const [w, h] of viewports) {
    await page.setViewportSize({ width: w, height: h })
    await page.waitForTimeout(220)
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, `ai-overview-${w}x${h}-expanded.png`) })
    await page.locator('.sidebar .collapse-button').click()
    await page.waitForTimeout(320)
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, `ai-overview-${w}x${h}-collapsed.png`) })
    await page.locator('.sidebar .collapse-button').click()
    await page.waitForTimeout(320)
  }

  // 8. I3 & J: 真实 SPA 侧边栏导航 20 次循环（无 page.goto）+ 多样本性能回归测量
  await page.setViewportSize({ width: 1440, height: 900 })
  const spaSwitchSamples = []
  const heapSamples = []
  for (let i = 0; i < 20; i += 1) {
    const t0 = Date.now()
    await page.locator('.sidebar .menu-item', { hasText: '数据概览' }).click()
    await expect(page.locator('.overview-page .ns-base-chart canvas')).toBeVisible()
    await page.locator('.sidebar .menu-item', { hasText: 'AI 服务管理' }).click()
    await expect(page.locator('.ai-overview .ns-base-chart canvas')).toBeVisible()
    spaSwitchSamples.push(Date.now() - t0)
    if (i % 5 === 4) {
      const h = await page.evaluate(() => performance.memory?.usedJSHeapSize ?? null)
      if (h !== null) heapSamples.push(h)
    }
  }

  // 离开所有图表页面到操作日志，验证活动实例与 ResizeObserver 归零
  await page.locator('.sidebar .menu-item', { hasText: '操作日志' }).click()
  await expect(page).toHaveURL(/\/admin\/logs/)
  await page.waitForTimeout(100)
  const metricsAfterLeave = await page.evaluate(() => window.__NANSHAN_CHART_METRICS__ || {})
  expect(metricsAfterLeave.activeInstances).toBe(0)
  expect(metricsAfterLeave.activeObservers).toBe(0)
  expect(await page.locator('canvas').count()).toBe(0)

  const perfSummary = {
    spaCycle20: summarizeSamples(spaSwitchSamples),
    metricsAfterLeave,
    heapSamples,
    chartChunkRequests: chartChunkRequests.length,
  }
  console.log('E2E_PERF_SUMMARY=', JSON.stringify(perfSummary))

  expect(consoleErrors).toEqual([])
  expect(pageErrors).toEqual([])
})
