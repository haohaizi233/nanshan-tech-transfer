import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('H5 production observer applies geometry, dwell time and render deduplication in Chromium', async ({ page }) => {
  const module = new URL('../../南山小程序/南山/subpackages/tech-transfer/api/ai-impression.mjs', import.meta.url)
  await page.route('**/p4-r4-impression-fixture', route => route.fulfill({
    contentType: 'text/html',
    body: '<main style="width:300px;height:200px;overflow:auto"><div style="height:300px"></div><article class="tracked-recommendation-card" style="height:100px"></article><div style="height:400px"></div></main>',
  }))
  await page.route('**/p4-r4-impression-module.mjs', async route => route.fulfill({
    contentType: 'text/javascript',
    body: await readFile(module, 'utf8'),
  }))
  await page.goto('/p4-r4-impression-fixture')
  await page.evaluate(async () => {
    const { createImpressionTracker, observeH5RecommendationCards } = await import('/p4-r4-impression-module.mjs')
    const root = document.querySelector('main')
    const payload = { recommendationId: 'rec-fixture', targetType: 'achievement', targetId: 1, position: 1 }
    window.impressionEvidence = { ratios: [], sent: [] }
    const tracker = createImpressionTracker(async event => window.impressionEvidence.sent.push(event))
    const start = () => observeH5RecommendationCards(root, (_, ratio, node) => {
      window.impressionEvidence.ratios.push(ratio)
      tracker.observe(node, payload, ratio)
    })
    let observer = start()
    window.rerenderCard = () => {
      observer.disconnect()
      tracker.pause()
      const card = root.querySelector('article')
      card.replaceWith(card.cloneNode())
      observer = start()
    }
  })
  const scrollTo = position => page.locator('main').evaluate((node, top) => { node.scrollTop = top }, position)
  const sent = () => page.evaluate(() => window.impressionEvidence.sent.length)
  await expect.poll(() => page.evaluate(() => window.impressionEvidence.ratios[0])).toBe(0)
  await scrollTo(130)
  await page.waitForTimeout(800)
  expect(await sent()).toBe(0)
  await scrollTo(180)
  await expect.poll(() => page.evaluate(() => window.impressionEvidence.ratios.at(-1))).toBeGreaterThan(0.5)
  await scrollTo(0)
  await page.waitForTimeout(800)
  expect(await sent()).toBe(0)
  await scrollTo(180)
  await expect.poll(sent, { timeout: 4000 }).toBe(1)
  await page.evaluate(() => window.rerenderCard())
  await page.waitForTimeout(800)
  expect(await sent()).toBe(1)
})
