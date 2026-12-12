import { defineConfig, devices } from '@playwright/test'

// The tests start their own servers (e2e/support/demo.ts): a real `image-roll serve` on a free
// port with a fresh demo roll and the built front end. `npm run test:e2e` builds first.
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : 4,
  fullyParallel: true,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    actionTimeout: 5_000,
    trace: 'on-first-retry',
    // The same on every machine, so the keycaps and the screenshots do not differ.
    locale: 'en-GB',
    timezoneId: 'Europe/Amsterdam',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
