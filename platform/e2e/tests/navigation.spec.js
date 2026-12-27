import { expect, test } from '@playwright/test';

import { activate, loginAsAdmin, loginWithPassword, uniqueEmail } from './helpers';

// Phase A of the navigation plan: the bottom bar, the new routes, the device page per role, refresh
// and the settings page. Runs after devices.spec.js (alphabetical, one worker): "E2E Garage" exists.
const TABS = ['Overview', 'Devices', 'History', 'Profile', 'Settings'];
const DEVICE = 'E2E Garage';

// An access token for the signed-in page (the refresh cookie answers one).
async function token(page) {
  const response = await page.request.post('/api/auth/refresh');
  expect(response.status(), 'refresh').toBe(200);
  return (await response.json()).access_token;
}

async function api(page, method, path, data) {
  const response = await page.request.fetch(`/api${path}`, {
    method,
    data,
    headers: { Authorization: `Bearer ${await token(page)}` },
  });
  expect(response.ok(), `${method} ${path}: ${response.status()}`).toBe(true);
  return response.json();
}

// A `user`-role password account, made by the admin through the API; its
// person chooses the password.
async function makeUser(adminPage) {
  const user = { email: uniqueEmail('nav'), password: 'e2e-nav-user-1' };
  await api(adminPage, 'POST', '/users', {
    email: user.email,
    first_name: 'Iria',
    role: 'user',
    auth_method: 'password',
  });
  await activate(adminPage.context().browser(), user.email, user.password);
  return user;
}

async function loginAsUser(page, user) {
  await loginWithPassword(page, user.email, user.password);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
}

async function deviceId(page) {
  const { items } = await api(page, 'GET', '/devices?size=100');
  return items.find((device) => device.name === DEVICE).id;
}

function bar(page) {
  return page.getByRole('navigation', { name: 'Main' });
}

async function tabLabels(page) {
  return bar(page).getByRole('link').allInnerTexts();
}

// Each tab's horizontal place and size (`expectSame` allows ± 0.5 px).
async function boxes(page) {
  return Promise.all(
    TABS.map(async (name) => {
      const box = await bar(page).getByRole('link', { name, exact: true }).boundingBox();
      return { name, x: box.x, width: box.width };
    }),
  );
}

function expectSame(before, after, moment) {
  after.forEach((box, i) => {
    expect(Math.abs(box.x - before[i].x), `${box.name} x ${moment}`).toBeLessThanOrEqual(0.5);
    expect(
      Math.abs(box.width - before[i].width),
      `${box.name} width ${moment}`,
    ).toBeLessThanOrEqual(0.5);
  });
}

test.describe('the bottom bar on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('its tabs never move or resize, and the tile follows the tab', async ({ page }) => {
    await loginAsAdmin(page);
    expect(await tabLabels(page)).toEqual(TABS);
    const start = await boxes(page);
    const tile = bar(page).locator('[data-nav-indicator]');

    for (const name of [...TABS.slice(1), TABS[0]]) {
      const link = bar(page).getByRole('link', { name, exact: true });
      await link.click();
      expectSame(start, await boxes(page), `right after opening ${name}`);
      await expect(link).toHaveAttribute('aria-current', 'page');
      // The tile's slide (240 ms) has ended: no running animation left on it.
      await expect
        .poll(() =>
          tile.evaluate((el) => el.getAnimations().filter((a) => a.playState === 'running').length),
        )
        .toBe(0);
      expectSame(start, await boxes(page), `after the tile reached ${name}`);
      const box = await tile.boundingBox();
      const tab = await link.boundingBox();
      const centre = box.x + box.width / 2;
      expect(centre, `tile under ${name}`).toBeGreaterThan(tab.x);
      expect(centre, `tile under ${name}`).toBeLessThan(tab.x + tab.width);
    }
  });
});

test('a user sees the same five tabs as the admin', async ({ page, browser }) => {
  await loginAsAdmin(page);
  expect(await tabLabels(page)).toEqual(TABS);
  const user = await makeUser(page);

  const context = await browser.newContext();
  const userPage = await context.newPage();
  await loginAsUser(userPage, user);
  expect(await tabLabels(userPage)).toEqual(TABS);
  await context.close();
});

test('old addresses lead to the new pages', async ({ page }) => {
  await loginAsAdmin(page);
  const id = await deviceId(page);

  await page.goto('/admin/users');
  await expect(page).toHaveURL(/\/settings\/users$/);
  await expect(page.getByRole('heading', { name: 'Users', level: 1 })).toBeVisible();

  await page.goto(`/admin/devices/${id}`);
  await expect(page).toHaveURL(new RegExp(`/devices/${id}$`));
  await expect(page.getByRole('heading', { name: DEVICE, level: 1 })).toBeVisible();
});

test('a user opens a device from its card and refreshes it; the admin also gets its administration', async ({
  page,
  browser,
}) => {
  await loginAsAdmin(page);
  const user = await makeUser(page);

  const context = await browser.newContext();
  const userPage = await context.newPage();
  await loginAsUser(userPage, user);
  // The card's header is a link to the device page.
  await userPage.getByRole('article', { name: DEVICE }).getByRole('link', { name: DEVICE }).click();
  await expect(userPage.getByRole('heading', { name: DEVICE, level: 1 })).toBeVisible();
  const information = userPage.getByRole('region', { name: 'Information' });
  await expect(information.getByText('WiFi signal')).toBeVisible();
  await expect(userPage.getByRole('region', { name: 'Stored on the device' })).toHaveCount(0);

  // "Refresh" reads the board now and the page shows what it answered.
  const refreshed = userPage.waitForResponse(
    (r) => r.request().method() === 'POST' && /\/api\/devices\/\d+\/refresh$/.test(r.url()),
  );
  await userPage.getByRole('button', { name: 'Refresh', exact: true }).click();
  const response = await refreshed;
  expect(response.status()).toBe(200);
  const fresh = await response.json();
  await expect(information.getByText(fresh.state.wifi.ip, { exact: true })).toBeVisible();
  await context.close();

  await page.goto(`/devices/${await deviceId(page)}`);
  await expect(page.getByRole('region', { name: 'Stored on the device' })).toBeVisible();
  await expect(
    page.getByRole('region', { name: 'Information' }).getByText('WiFi signal'),
  ).toBeVisible();
});

test('settings: the status for a user; services and users for the admin', async ({
  page,
  browser,
}) => {
  await loginAsAdmin(page);
  const user = await makeUser(page);

  await bar(page).getByRole('link', { name: 'Settings', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Platform status' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Services' })).toBeVisible();
  await page.getByRole('link', { name: 'Users', exact: true }).click();
  await expect(page).toHaveURL(/\/settings\/users$/);
  await expect(bar(page).getByRole('link', { name: 'Settings', exact: true })).toHaveAttribute(
    'aria-current',
    'page',
  );

  const context = await browser.newContext();
  const userPage = await context.newPage();
  await loginAsUser(userPage, user);
  await bar(userPage).getByRole('link', { name: 'Settings', exact: true }).click();
  const status = userPage.getByRole('region', { name: 'Platform status' });
  await expect(status.getByText(/^\d+ of \d+ online$/)).toBeVisible();
  await expect(userPage.getByRole('region', { name: 'Services' })).toHaveCount(0);
  await expect(userPage.getByRole('link', { name: 'Users', exact: true })).toHaveCount(0);
  await context.close();
});
