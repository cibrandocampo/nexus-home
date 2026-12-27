import { readFileSync } from 'node:fs';

import { expect, test } from '@playwright/test';

import {
  createUser,
  loginAsAdmin,
  loginWithPassword,
  logout,
  openWithPin,
  reject,
  setAccess,
  signUp,
  uniqueEmail,
} from './helpers';

// Two simulated garage boards (platform/simulator) in the e2e stack, at fixed addresses inside the
// server's SCAN_RANGES: "E2E Garage" with a token, "New Garage" without one. The specs build on each
// other (the boards are added once), so they run in order.
const SIM = process.env.SIM_URL ?? 'http://localhost:8081';
const SIM_TOKEN = process.env.SIM_TOKEN ?? 'e2e-sim-token';
const USER = { email: uniqueEmail('devices'), password: 'e2e-devices-user-1', first: 'Ana' };

test.describe.configure({ mode: 'serial' });

async function loginAsUser(page) {
  await loginWithPassword(page, USER.email, USER.password);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
}

// A simulator test hook (not on real boards): button presses, going offline…
async function hook(request, name, body = {}) {
  const response = await request.post(`${SIM}/sim/${name}`, { data: body });
  expect(response.status(), `/sim/${name}`).toBe(200);
}

function card(page, name = 'E2E Garage') {
  return page.getByRole('article', { name });
}

// The door's state line (announced as a status), not a button with the same word.
function door(page) {
  return card(page).getByRole('status').first();
}

async function confirmDoor(page, action, title) {
  await card(page).getByRole('button', { name: action, exact: true }).click();
  const dialog = page.getByRole('dialog', { name: title });
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await dialog.getByRole('button', { name: `${action} the door` }).click();
}

test('an administrator scans the network and adds both boards', async ({ page }) => {
  await loginAsAdmin(page);
  await expect(page.getByText('No devices yet.')).toBeVisible();
  await page.getByRole('link', { name: 'Add a device' }).click();
  await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();

  await expect(page.getByLabel('Network ranges')).toHaveValue(
    process.env.SCAN_RANGES ?? '172.31.250.0/28',
  );
  await page.getByRole('button', { name: 'Scan the network' }).click();
  await expect(page.getByText(/^2 devices found among 14 addresses/)).toBeVisible({
    timeout: 30_000,
  });

  // Without their token the boards only say their id.
  // The board with a token: a wrong one is refused, the right one accepted.
  await page.getByRole('button', { name: 'Add garage-e2e001' }).click();
  let dialog = page.getByRole('dialog', { name: 'Add a device' });
  await dialog.getByLabel('Access token').fill('not-the-token');
  await dialog.getByRole('button', { name: 'Add device' }).click();
  await expect(dialog.getByRole('alert')).toHaveText(
    'The device refused this token. Check it and try again.',
  );
  await dialog.getByLabel('Access token').fill(SIM_TOKEN);
  await dialog.getByRole('button', { name: 'Add device' }).click();
  await expect(page.getByText('E2E Garage added.')).toBeVisible();

  // The new board without a token: the platform gives it one.
  await page.getByRole('button', { name: 'Add garage-e2e002' }).click();
  dialog = page.getByRole('dialog', { name: 'Add a device' });
  await dialog.getByRole('button', { name: 'Add device' }).click();
  await expect(page.getByText('New Garage added.')).toBeVisible();

  const table = page.getByRole('table');
  await expect(table.getByRole('link', { name: 'E2E Garage' })).toBeVisible();
  await expect(table.getByRole('link', { name: 'New Garage' })).toBeVisible();

  await createUser(page, {
    email: USER.email,
    first: USER.first,
    last: 'Door',
    method: 'Password',
    password: USER.password,
  });
  await logout(page);
});

test('a user opens the door with a PIN and closes it, confirming first', async ({ page }) => {
  await loginAsUser(page);
  await expect(door(page)).toHaveText('Closed');

  await card(page).getByRole('button', { name: 'Open', exact: true }).click();
  await openWithPin(page.getByRole('dialog', { name: 'Open the door of E2E Garage?' }), '4071');
  await expect(door(page)).toHaveText('Opening');
  // 20 s of travel at the simulators' 10× speed.
  await expect(door(page)).toHaveText('Open');
  await expect(card(page).getByText(/moved by the app$/)).toBeVisible();

  await confirmDoor(page, 'Close', 'Close the door of E2E Garage?');
  await expect(door(page)).toHaveText('Closed');
});

test('a user turns the light on for ten minutes from the device page', async ({ page }) => {
  await loginAsUser(page);
  await card(page).getByRole('link', { name: 'E2E Garage' }).click();
  await expect(page.getByRole('heading', { name: 'E2E Garage', level: 1 })).toBeVisible();

  const light = page.getByRole('region', { name: 'Light' });
  await light.getByRole('combobox', { name: 'Keep the light on' }).click();
  await page.getByRole('option', { name: '10 minutes' }).click();
  await light.getByRole('button', { name: 'Turn on' }).click();
  await expect(light.getByText(/^Light on, \d+ mins?(, \d+ secs?)? left$/)).toBeVisible();
  await light.getByRole('button', { name: 'Turn off' }).click();
  await expect(light.getByText('Light off', { exact: true })).toBeVisible();
});

test('a button press shows on the dashboard and in the history, with who did what', async ({
  page,
}) => {
  await loginAsUser(page);
  await hook(page.request, 'button');

  await expect(card(page).getByText(/moved by the button$/)).toBeVisible();
  await expect(door(page)).toHaveText('Open');

  await page.getByRole('link', { name: 'History' }).click();
  await expect(page.getByRole('heading', { name: 'History', level: 1 })).toBeVisible();
  await expect(
    page
      .getByRole('listitem')
      .filter({ hasText: 'Door opening' })
      .filter({ hasText: 'button or remote' })
      .first(),
  ).toBeVisible({ timeout: 20_000 });
  // The user's own command earlier, named.
  await expect(
    page
      .getByRole('listitem')
      .filter({ hasText: 'Door opening' })
      .filter({ hasText: 'by Ana Door' })
      .first(),
  ).toBeVisible();

  // Close it again for the next specs (by the button, as a person would).
  await page.goto('/');
  await expect(door(page)).toHaveText('Open');
  await hook(page.request, 'button');
  await expect(door(page)).toHaveText('Closed');
});

test('a board that stops answering shows offline, then online again', async ({ page }) => {
  await loginAsUser(page);
  await expect(card(page).getByText('Online')).toBeVisible();

  // Real seconds (the simulator's speed does not apply here): long enough to see offline, which the
  // platform notices within about 20 s for a board that pushes (its next heartbeat, HEARTBEAT_S 10,
  // then three reads that time out), short enough to come back.
  test.setTimeout(120_000);
  await hook(page.request, 'offline', { seconds: 40 });

  await expect(card(page).getByText(/^Offline, last seen /)).toBeVisible({ timeout: 38_000 });
  await expect(card(page).getByRole('button', { name: 'Turn on' })).toBeDisabled();
  await expect(card(page).getByText('Online')).toBeVisible({ timeout: 40_000 });
});

test('an administrator changes the light time and the token; the board keeps working', async ({
  page,
}) => {
  await loginAsAdmin(page);
  await page.goto('/devices');
  await page.getByRole('link', { name: 'E2E Garage' }).click();
  await expect(page.getByRole('heading', { name: 'E2E Garage', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Stored on the device' })).toBeVisible();

  const lightTime = page.getByRole('textbox', { name: 'Light time (seconds)' });
  await expect(lightTime).toHaveValue('120');
  await lightTime.fill('300');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Settings saved.')).toBeVisible();

  await page.getByRole('button', { name: 'Change the token' }).click();
  const dialog = page.getByRole('dialog', { name: 'Change the token of E2E Garage?' });
  await dialog.getByRole('button', { name: 'Change the token' }).click();
  await expect(page.getByText('Token changed.')).toBeVisible();

  // The old token no longer works on the board; the platform has the new one.
  const refused = await page.request.post(`${SIM}/api/v1/light/on`, {
    headers: { Authorization: `Bearer ${SIM_TOKEN}` },
  });
  expect(refused.status()).toBe(401);
  await page.goto('/');
  await card(page).getByRole('button', { name: 'Turn on' }).click();
  await expect(card(page).getByText(/^Light on/)).toBeVisible();
  await card(page).getByRole('button', { name: 'Turn off' }).click();
  await expect(card(page).getByText('Light off', { exact: true })).toBeVisible();
});

test('only administrators reach the device administration', async ({ page, browser }) => {
  await loginAsUser(page);
  // A user sees the devices, not their administration.
  await page.getByRole('link', { name: 'Devices', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add by address' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Refresh all' })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Actions for/ })).toHaveCount(0);
  // Each row: name, status, firmware, IP and signal; the whole row opens the device.
  const row = page.getByRole('row', { name: /E2E Garage/ });
  await expect(row.getByRole('cell').nth(1)).toHaveText('Online');
  await expect(row.getByRole('cell').nth(2)).toHaveText(/^\d+\.\d+\.\d+/);
  await expect(row.getByRole('cell').nth(3)).toHaveText(/^\d+\.\d+\.\d+\.\d+$/);
  await expect(row.getByRole('cell').nth(4)).toHaveText(/^(Excellent|Good|Weak|Poor)$/);
  await page.goto('/devices/firmware');
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible();
  // A user opens a device: its information, none of its administration.
  await page.goto('/devices');
  // A click on the status cell: the name's link covers the row and takes it (Playwright's own
  // check would refuse, seeing the link on top; the mouse lands where a person would click).
  const status = await page
    .getByRole('row', { name: /E2E Garage/ })
    .getByRole('cell')
    .nth(1)
    .boundingBox();
  await page.mouse.click(status.x + status.width / 2, status.y + status.height / 2);
  await expect(page.getByRole('heading', { name: 'E2E Garage', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Information' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Refresh' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Stored on the device' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Restart' })).toHaveCount(0);

  // A person who waits for approval has no session: the device pages ask them to sign in.
  const waiting = uniqueEmail('devices-waiting');
  const visitor = await browser.newContext();
  const visitorPage = await visitor.newPage();
  await setAccess({ otp: 'signup' });
  try {
    await signUp(visitorPage, waiting);
    for (const path of ['/devices', '/']) {
      await visitorPage.goto(path);
      await expect(visitorPage).toHaveURL(/\/login$/);
    }
    await visitorPage.goto('about:blank');
    await loginAsAdmin(visitorPage);
    await reject(visitorPage, waiting);
  } finally {
    await setAccess({ otp: 'login' });
    await visitor.close();
  }
});

// A newer release (its answer is made up: the stack has no releases): the dashboard's button leads to the
// firmware, first on the device page and clear of the fixed header.
test('the dashboard takes an administrator to the update', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAsAdmin(page);
  await page.route(/\/api\/devices\/\d+\/firmware$/, async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), latest_version: '9.0.0', update_available: true },
    });
  });
  await page.goto('/');
  const notice = card(page).getByRole('group', { name: 'Update available: 9.0.0' });
  await notice.getByRole('link', { name: 'Update E2E Garage' }).click();

  const firmware = page.getByRole('region', { name: 'Firmware' });
  await expect(firmware.getByRole('button', { name: 'Update', exact: true })).toBeInViewport();
  await expect(page.getByRole('region', { name: 'Stored on the device' })).toBeAttached();
  const header = await page.getByRole('banner').boundingBox();
  const title = await firmware.getByRole('heading', { name: 'Firmware' }).boundingBox();
  expect(title.y).toBeGreaterThanOrEqual(header.y + header.height);
  const doorBlock = await page.getByRole('region', { name: 'Door' }).boundingBox();
  expect(title.y).toBeLessThan(doorBlock.y);
});

// Firmware: an uploaded test build is installed on E2E Garage through the platform, which serves the
// file to the simulator (DEVICE_BASE_URL is the server itself here) and follows it to the end.
const OTA = new URL('./fixtures/garage-synthetic.ota', import.meta.url).pathname;

async function upload(page, version) {
  await page.getByRole('button', { name: 'Upload a file' }).click();
  const dialog = page.getByRole('dialog', { name: 'Upload a file' });
  await dialog.getByRole('textbox', { name: 'Version' }).fill(version);
  await dialog.locator('input[type="file"]').setInputFiles({
    name: `garage-${version}.ota`,
    mimeType: 'application/octet-stream',
    buffer: readFileSync(OTA),
  });
  await dialog.getByRole('button', { name: 'Upload', exact: true }).click();
  await expect(page.getByText(`${version} uploaded.`)).toBeVisible();
}

test('an administrator uploads a build and installs it on a board', async ({ page }) => {
  await loginAsAdmin(page);
  await page.goto('/devices');
  await page.getByRole('link', { name: 'Firmware catalogue' }).click();
  await expect(page.getByRole('heading', { name: 'Firmware', level: 1 })).toBeVisible();
  await upload(page, '3.9.0-e2e');
  await upload(page, '2.0.5-e2e');
  const files = page.getByRole('region', { name: 'Garage controller' });
  await expect(files.getByText('3.9.0-e2e', { exact: true })).toBeVisible();

  await page.goto('/devices');
  await page.getByRole('table').getByRole('link', { name: 'E2E Garage' }).click();
  const firmware = page.getByRole('region', { name: 'Firmware' });
  await expect(firmware.getByText('Installed: 3.0.0')).toBeVisible();

  // An older version is warned before installing; a test version too.
  await firmware.getByRole('button', { name: 'Install a version…' }).click();
  let dialog = page.getByRole('dialog', { name: 'Install firmware on E2E Garage' });
  await dialog.getByLabel('Version').click();
  await page.getByRole('option', { name: '2.0.5-e2e (uploaded)' }).click();
  await expect(dialog.getByText('Older version')).toBeVisible();
  await expect(dialog.getByText('Test version')).toBeVisible();
  await dialog.getByRole('button', { name: 'Cancel' }).click();

  await firmware.getByRole('button', { name: 'Install a version…' }).click();
  dialog = page.getByRole('dialog', { name: 'Install firmware on E2E Garage' });
  await dialog.getByLabel('Version').click();
  await page.getByRole('option', { name: '3.9.0-e2e (uploaded)' }).click();
  await expect(dialog.getByText('Older version')).toHaveCount(0);
  await dialog.getByRole('button', { name: 'Install 3.9.0-e2e' }).click();

  const status = firmware.getByRole('status');
  await expect(status).toHaveText(/Installing 3.9.0-e2e/);
  await expect(firmware.getByRole('button', { name: 'Install a version…' })).toBeDisabled();

  // A second install while one runs is refused by the server too.
  const { access_token: token } = await (await page.request.post('/api/auth/refresh')).json();
  const id = new URL(page.url()).pathname.split('/')[2]; // /devices/<id>
  const second = await page.request.post(`/api/devices/${id}/firmware`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { version: '3.9.0-e2e' },
  });
  expect(second.status()).toBe(409);
  expect((await second.json()).error.code).toBe('update_in_progress');

  await expect(status).toHaveText(/Installed 3.9.0-e2e \(was 3.0.0\)/, { timeout: 45_000 });
  await expect(firmware.getByText('Installed: 3.9.0-e2e')).toBeVisible();

  // The device page shows the new version.
  await page.goto(`/devices/${id}`);
  const about = page.getByRole('region', { name: 'Information' });
  await expect(about.getByText('3.9.0-e2e')).toBeVisible();
});
