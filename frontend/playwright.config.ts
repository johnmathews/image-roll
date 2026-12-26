import { defineConfig, devices } from '@playwright/test'

// The tests start their own servers (e2e/support/demo.ts): a real `image-roll serve` on a free
// port with a demo roll of its own and the built front end. `npm run test:e2e` builds first.
// Global setup builds the demo dataset once, and each server starts from a copy of it.
export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/support/global-setup.ts',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  // A GitHub runner has four cores, and CI splits the suite over three of them (ci.yml).
  workers: 4,
  fullyParallel: true,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    actionTimeout: 5_000,
    trace: 'on-first-retry',
    // The same on every machine, so the keycaps and the screenshots do not differ.
    locale: 'en-GB',
    timezoneId: 'Europe/Amsterdam',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    // The drawing of an edit is held to the server's in the engine of an iPhone too.
    {
      name: 'webkit',
      use: { ...devices['Desktop Safari'] },
      testMatch: 'drawing.spec.ts',
    },
  ],
})
