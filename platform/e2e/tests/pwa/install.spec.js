import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { chromium, expect, test } from '@playwright/test';

import { PWA_BROWSER } from '../../playwright.config.js';

// The installed app: manifest, icons, the service worker and what Chrome needs to offer the install.

// Width and height of a PNG, from its IHDR chunk.
function pngSize(bytes) {
  return `${bytes.readUInt32BE(16)}x${bytes.readUInt32BE(20)}`;
}

async function controlled(page) {
  await page.goto('/login');
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await expect
    .poll(() => page.evaluate(() => navigator.serviceWorker.controller !== null))
    .toBe(true);
}

test('the app links a manifest with its name, standalone display and four icons', async ({
  page,
}) => {
  await page.goto('/login');
  const href = await page.locator('link[rel="manifest"]').getAttribute('href');
  expect(href).toBe('/manifest.webmanifest');

  const response = await page.request.get(href);
  expect(response.status()).toBe(200);
  const manifest = await response.json();
  expect(manifest).toMatchObject({ name: 'nexusHome', display: 'standalone', start_url: '/' });
  expect(manifest.icons).toHaveLength(4);
  for (const icon of manifest.icons) {
    const file = await page.request.get(icon.src);
    expect(file.headers()['content-type'], icon.src).toBe('image/png');
    expect(pngSize(await file.body()), icon.src).toBe(icon.sizes);
  }
});

test('the service worker registers and controls the page', async ({ page }) => {
  await controlled(page);
  expect(await page.evaluate(() => navigator.serviceWorker.controller.scriptURL)).toMatch(
    /\/sw\.js$/,
  );
});

test('an API address is never answered with the cached app, even with the server failing', async ({
  page,
  context,
}) => {
  await controlled(page);

  let response = await page.goto('/api/nope');
  expect(response.status()).toBe(404);
  expect(await response.json()).toMatchObject({ error: { code: 'not_found' } });

  // Navigations answer 502: the worker falls back to the cached app for pages, never for /api.
  await context.route(
    (url) => url.pathname.startsWith('/api/'),
    (route) =>
      route.request().isNavigationRequest()
        ? route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>Bad Gateway</h1>' })
        : route.fallback(),
  );
  response = await page.goto('/api/nope');
  expect(response.status()).toBe(502);
  await expect(page.getByRole('heading', { name: 'Bad Gateway' })).toBeVisible();
  await expect(page.locator('#root')).toHaveCount(0); // not the cached app
});

test('Chrome finds the app installable', async ({ baseURL }, testInfo) => {
  // Installability is not checked in an incognito context, which is what a normal Playwright
  // context is: a persistent profile, thrown away afterwards.
  const profile = mkdtempSync(join(tmpdir(), 'pwa-profile-'));
  const context = await chromium.launchPersistentContext(profile, {
    ...PWA_BROWSER,
    baseURL,
    locale: 'en-GB',
  });
  try {
    const page = await context.newPage();
    await controlled(page);
    const cdp = await context.newCDPSession(page);
    const { installabilityErrors } = await cdp.send('Page.getInstallabilityErrors');
    writeFileSync(
      join(testInfo.config.rootDir, '..', 'artifacts', 'installability.json'),
      `${JSON.stringify(installabilityErrors, null, 2)}\n`,
    );
    expect(installabilityErrors).toEqual([]);
  } finally {
    await context.close();
    rmSync(profile, { recursive: true, force: true });
  }
});
