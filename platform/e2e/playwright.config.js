import { defineConfig, devices } from '@playwright/test';

const BASE_URL = process.env.BASE_URL ?? 'http://localhost:8000';

// http://server:8000 is not a secure origin, so no service worker would run: the installed-app specs
// tell Chromium to treat it as one. Only the full Chromium (`channel: 'chromium'`) honours the flag,
// the default headless shell ignores it.
export const PWA_BROWSER = {
  channel: 'chromium',
  args: [`--unsafely-treat-insecure-origin-as-secure=${new URL(BASE_URL).origin}`],
};

// The specs share one database and one administrator; they run one at a time so a guard such as
// "last administrator" sees a known state. Every spec creates its own users with unique emails.
export default defineConfig({
  testDir: './tests',
  globalSetup: './global-setup.js',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  outputDir: 'artifacts/test-results',
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'artifacts/report' }]],
  use: {
    baseURL: BASE_URL,
    locale: 'en-GB',
    colorScheme: 'light',
    actionTimeout: 15_000,
    navigationTimeout: 15_000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      // The server as it answers: the app's service worker, which would answer navigations from its
      // cache, is blocked.
      name: 'chromium',
      testIgnore: /pwa\/.*\.spec\.js/,
      use: { ...devices['Desktop Chrome'], serviceWorkers: 'block' },
    },
    {
      // The installed app, with its service worker. Depends on `chromium`: the connection spec needs
      // the simulator board that devices.spec.js adds, so `--project pwa` runs `chromium` first.
      name: 'pwa',
      testMatch: /pwa\/.*\.spec\.js/,
      dependencies: ['chromium'],
      use: {
        ...devices['Desktop Chrome'],
        channel: PWA_BROWSER.channel,
        launchOptions: { args: PWA_BROWSER.args },
      },
    },
  ],
});
