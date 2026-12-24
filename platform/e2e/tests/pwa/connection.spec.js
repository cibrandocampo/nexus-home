import { expect, test } from '@playwright/test';

import { loginAsAdmin, openWithPin } from '../helpers';

// The platform out of reach, as the installed app sees it: the grey layer while it is down, nothing
// usable underneath, back by itself. Uses the simulator board "E2E Garage" that devices.spec.js added
// (the `chromium` project runs first).
const SIM = process.env.SIM_URL ?? 'http://localhost:8081';
const TITLE = 'No connection to nexusHome';
const API = (url) => url.pathname.startsWith('/api/');

test.describe.configure({ mode: 'serial' });

function layer(page) {
  return page.getByRole('dialog', { name: TITLE });
}

function doorRegion(page) {
  return page.getByRole('region', { name: 'Door' });
}

async function simRequests(request) {
  const response = await request.get(`${SIM}/sim/status`);
  expect(response.status()).toBe(200);
  return (await response.json()).requests;
}

// Signed in, on the device page of E2E Garage, its door state on screen.
async function onDevicePage(page) {
  await loginAsAdmin(page);
  await page.goto('/devices');
  await page.getByRole('link', { name: 'E2E Garage' }).click();
  await expect(page.getByRole('heading', { name: 'E2E Garage', level: 1 })).toBeVisible();
  await expect(doorRegion(page).getByRole('status').first()).toHaveText('Closed');
}

// While the layer is up, a click on the door button reaches nothing.
async function blocked(page) {
  let sent = 0;
  const count = (request) => {
    if (request.url().includes('/entities/')) sent += 1;
  };
  page.on('request', count);
  await expect(
    doorRegion(page).getByRole('button', { name: 'Open', exact: true }).click({ timeout: 1500 }),
  ).rejects.toThrow();
  page.off('request', count);
  expect(sent).toBe(0);
}

for (const [name, answer] of [
  ['refused', (route) => route.abort()],
  [
    'answered 502 by the proxy',
    (route) => route.fulfill({ status: 502, contentType: 'text/html', body: 'Bad Gateway' }),
  ],
]) {
  test(`the layer covers the app while every request is ${name}, and goes when they answer`, async ({
    page,
    context,
  }) => {
    await onDevicePage(page);

    await context.route(API, answer);
    await expect(layer(page)).toBeVisible({ timeout: 15_000 });
    await blocked(page);

    await context.unroute(API);
    await expect(layer(page)).toBeHidden({ timeout: 10_000 });
    await expect(doorRegion(page).getByRole('status').first()).toHaveText('Closed');
  });
}

test('one failed request with the platform fine never shows the layer', async ({
  page,
  context,
}) => {
  await onDevicePage(page);
  let health = 0;
  page.on('response', (response) => {
    if (response.url().endsWith('/api/health') && response.status() === 200) health += 1;
  });
  let failed = 0;
  page.on('requestfailed', (request) => {
    if (/\/api\/devices\/\d+$/.test(new URL(request.url()).pathname)) failed += 1;
  });

  // The next poll of the device fails once; the check that follows finds the platform answering.
  await context.route(
    (url) => /^\/api\/devices\/\d+$/.test(url.pathname),
    (route) => route.abort(),
    { times: 1 },
  );
  await expect.poll(() => failed, { timeout: 15_000 }).toBe(1);
  await expect.poll(() => health, { timeout: 15_000 }).toBeGreaterThan(0);
  await page.waitForTimeout(1000);
  await expect(layer(page)).toBeHidden();
  await expect(doorRegion(page).getByRole('status').first()).toHaveText('Closed');
});

test('offline shows the layer; a door command cut by the drop is never sent again', async ({
  page,
  context,
}) => {
  await onDevicePage(page);
  const before = await simRequests(page.request);

  // The command is on its way when the connection goes.
  let release;
  const offline = new Promise((resolve) => {
    release = resolve;
  });
  await context.route(
    (url) => url.pathname.includes('/entities/'),
    async (route) => {
      await offline;
      await route.abort();
    },
  );
  await doorRegion(page).getByRole('button', { name: 'Open', exact: true }).click();
  const confirm = page.getByRole('dialog', { name: 'Open the door of E2E Garage?' });
  await openWithPin(confirm, '4071');
  await context.setOffline(true);
  release();
  await expect(layer(page)).toBeVisible({ timeout: 10_000 });

  await context.unroute((url) => url.pathname.includes('/entities/'));
  await context.setOffline(false);
  await expect(layer(page)).toBeHidden({ timeout: 10_000 });
  await expect(confirm.getByRole('alert')).toContainText('the door may be moving');
  await page.waitForTimeout(3000);
  await confirm.getByRole('button', { name: 'Cancel' }).click();

  const after = await simRequests(page.request);
  // The board's door commands (api/v1/door/open…): the platform's own polls do not count.
  const commands = (requests) =>
    Object.entries(requests).filter(([path]) => path.startsWith('/api/v1/door/'));
  expect(commands(after)).toEqual(commands(before));
  await expect(doorRegion(page).getByRole('status').first()).toHaveText('Closed');
});

test("a board that does not answer is the board's problem: a message, never the layer", async ({
  page,
}) => {
  await onDevicePage(page);
  const response = await page.request.post(`${SIM}/sim/offline`, { data: { seconds: 8 } });
  expect(response.status()).toBe(200);

  await page
    .getByRole('region', { name: 'Light' })
    .getByRole('button', { name: 'Turn on' })
    .click();
  await expect(page.getByText('The device did not answer. Try again in a moment.')).toBeVisible({
    timeout: 15_000,
  });
  await expect(layer(page)).toBeHidden();
  // Let the board come back for whatever runs next.
  await expect(
    page.getByRole('region', { name: 'Light' }).getByRole('button', { name: 'Turn on' }),
  ).toBeEnabled({ timeout: 30_000 });
});

test('a cold start with the platform out of reach: the cached app and the layer, never the sign-in page', async ({
  page,
  context,
}) => {
  await onDevicePage(page);
  // The worker controls the page from here on (installed on the first visit).
  await expect
    .poll(() => page.evaluate(() => navigator.serviceWorker.controller !== null))
    .toBe(true);

  await context.route(
    () => true,
    (route) =>
      route.request().isNavigationRequest()
        ? route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>Bad Gateway</h1>' })
        : route.fallback(),
  );
  await page.reload();
  // The app from the precache, not the proxy's page.
  await expect(page.getByRole('heading', { name: 'Bad Gateway' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'E2E Garage', level: 1 })).toBeVisible();

  let signIn = false;
  await context.route(API, (route) => route.abort());
  await page.reload();
  const watch = setInterval(async () => {
    if (
      await page
        .getByRole('heading', { name: 'Sign in' })
        .isVisible()
        .catch(() => false)
    )
      signIn = true;
  }, 100);
  await expect(layer(page)).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(3000);
  clearInterval(watch);
  expect(signIn).toBe(false);

  await context.unrouteAll();
  await expect(layer(page)).toBeHidden({ timeout: 10_000 });
  await expect(page.getByRole('heading', { name: 'E2E Garage', level: 1 })).toBeVisible();
});
