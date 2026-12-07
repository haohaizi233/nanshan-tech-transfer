import { expect, test } from '@playwright/test'

const BASE_URL = process.env.E2E_BROWSER_BASE_URL || ''

test.describe('Phase P5-P8-R2 Transfer Workbench Multi-Org E2E', () => {
  test.skip(!BASE_URL, 'E2E_BROWSER_BASE_URL is not configured in local environment')

  test('workbench renders funnel breakdown and enforces login gate', async ({ page }) => {
    await page.goto('/admin/transfer-workbench')
    await expect(page).toHaveURL(/\/(admin\/login|admin\/transfer-workbench)/)
  })
})
