import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 90000,
  expect: { timeout: 25000 },
  use: {
    baseURL: process.env.NOVA_TEST_FRONTEND || 'http://localhost:5173',
    channel: process.env.NOVA_TEST_BROWSER || 'chrome',
    actionTimeout: 18000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
