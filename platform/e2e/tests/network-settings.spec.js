import { expect, test } from '@playwright/test';

import { ADMIN, loginAsAdmin, openWithPin } from './helpers';

// The networks to scan and the address for the boards, on the settings page. Uses the two boards and
// the uploaded builds of devices.spec.js (the spec files run in order, one worker). The stack's
// SCAN_RANGES and DEVICE_BASE_URL were imported on its first start: every test puts both back, and
// waits until both boards push here again (push.spec.js counts them).
const DEVICE = 'E2E Garage';
const PIN = '4826';
const BOARDS_READY = { timeout: 40_000 };

let seeded;

async function settingsApi(request) {
  const { access_token: token } = await (
    await request.post('/api/auth/login/verify', { data: ADMIN })
  ).json();
  const headers = { Authorization: `Bearer ${token}` };
  return async (data) => {
    const response = data
      ? await request.patch('/api/settings/devices', { data, headers })
      : await request.get('/api/settings/devices', { headers });
    expect(response.status(), 'the settings API').toBe(200);
    return response.json();
  };
}

test.beforeAll(async ({ request }) => {
  const { scan_ranges, device_base_url } = await (await settingsApi(request))();
  seeded = { scan_ranges, device_base_url };
});

test.afterEach(async ({ request }) => {
  const api = await settingsApi(request);
  await api(seeded);
  await expect
    .poll(async () => (await api()).boards.map(({ status }) => status), BOARDS_READY)
    .toEqual(['sending', 'sending']);
});

function service(page, title) {
  return page
    .getByRole('region', { name: 'Services' })
    .getByRole('listitem')
    .filter({ hasText: title });
}

async function openSettings(page) {
  await loginAsAdmin(page);
  await page.goto('/settings');
  const address = service(page, 'Address for the boards');
  await expect(address.getByText(seeded.device_base_url)).toBeVisible();
  return address;
}

// Saves an address through both steps of its dialog; without one, the address it has.
async function useAddress(page, value) {
  await page.getByRole('button', { name: 'Edit the address for the boards' }).click();
  const dialog = page.getByRole('dialog', { name: 'Address for the boards' });
  if (value) await dialog.getByRole('textbox', { name: 'Address of this app' }).fill(value);
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByText(/will send their access token there: .*E2E Garage/)).toBeVisible();
  await dialog.getByRole('button', { name: 'Use this address' }).click();
  await expect(dialog).toHaveCount(0);
}

test('the next scan looks at the networks an administrator saves', async ({ page }) => {
  await openSettings(page);
  await page.getByRole('button', { name: 'Edit the networks to scan' }).click();
  const dialog = page.getByRole('dialog', { name: 'Networks to scan' });
  const [first, second] = [10, 11].map((last) =>
    seeded.scan_ranges[0].replace(/\d+\/\d+$/, String(last)),
  );
  await dialog.getByRole('textbox', { name: 'Networks' }).fill(`${first}, ${second}`);
  await dialog.getByRole('button', { name: 'Save changes' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(service(page, 'Networks to scan')).toContainText(`${first}, ${second}`);

  await page.goto('/devices');
  await expect(page.getByLabel('Network ranges')).toHaveValue(`${first}, ${second}`);
  await page.getByRole('button', { name: 'Scan the network' }).click();
  await expect(page.getByText(/^2 devices found among 2 addresses/)).toBeVisible({
    timeout: 30_000,
  });
});

test('the boards prove a saved address again, even the same one', async ({ page }) => {
  const address = await openSettings(page);
  await expect(address.getByText('2 of 2 boards send their state')).toBeVisible(BOARDS_READY);

  await useAddress(page);

  await expect(address.getByText('0 of 2 boards send their state')).toBeVisible();
  await expect(address.getByText('2 of 2 boards send their state')).toBeVisible(BOARDS_READY);
});

test('with a wrong address the door still works, updates wait, and the page says so', async ({
  page,
}) => {
  test.setTimeout(150_000);
  const address = await openSettings(page);
  await useAddress(page, seeded.device_base_url.replace(/:\d+$/, ':9')); // nothing listens there
  await expect(address.getByText(`${DEVICE} cannot reach this address`)).toBeVisible({
    timeout: 60_000,
  });
  await expect(
    page
      .getByRole('region', { name: 'Platform status' })
      .getByText('2 devices cannot send their state to the platform'),
  ).toBeVisible({ timeout: 60_000 });

  await address.getByRole('link', { name: DEVICE }).click();
  await expect(page.getByRole('heading', { name: DEVICE, level: 1 })).toBeVisible();
  const door = page.getByRole('region', { name: 'Door' });
  await door.getByRole('button', { name: 'Open', exact: true }).click();
  await openWithPin(page.getByRole('dialog', { name: `Open the door of ${DEVICE}?` }), PIN);
  await expect(door.getByRole('status').first()).toHaveText('Open');
  await door.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Close the door' }).click();
  await expect(door.getByRole('status').first()).toHaveText('Closed');

  await page
    .getByRole('region', { name: 'Firmware' })
    .getByRole('button', { name: 'Install a version…' })
    .click();
  const dialog = page.getByRole('dialog', {
    name: `Install firmware on ${DEVICE}`,
  });
  await dialog.getByLabel('Version').click();
  await page.getByRole('option', { name: '2.0.5-e2e (uploaded)' }).click();
  await dialog.getByRole('button', { name: 'Install 2.0.5-e2e' }).click();
  await expect(
    dialog.getByRole('alert').filter({ hasText: 'has not reached the platform' }),
  ).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Install anyway' })).toHaveCount(0);
  await dialog.getByRole('link', { name: 'See the address in Settings' }).click();

  await useAddress(page, seeded.device_base_url);
  await expect(address.getByText('2 of 2 boards send their state')).toBeVisible({
    timeout: 60_000,
  });
});
