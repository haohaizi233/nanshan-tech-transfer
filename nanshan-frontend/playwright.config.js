import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  forbidOnly: true,
  timeout: 120000,
  outputDir: process.env.E2E_BROWSER_OUTPUT,
  reporter: [['list'], ['junit', { outputFile: `${process.env.E2E_BROWSER_OUTPUT || 'test-results'}/junit.xml` }]],
  use: {
    baseURL: process.env.E2E_BROWSER_BASE_URL,
    screenshot: 'only-on-failure',
    trace: 'off',
  },
})
