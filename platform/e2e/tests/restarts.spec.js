import { expect, test } from '@playwright/test';

import { loginAsAdmin } from './helpers';

// Which state is the newest and which events are new come from the board's `boot_id`, `rev` and `seq`,
// never from comparing clocks. Uses "E2E Garage", which devices.spec.js adds (the spec files run in
// order, one worker), and leaves its door closed.
const SIM = process.env.SIM_URL ?? 'http://localhost:8081';

test.describe.configure({ mode: 'serial' });

async function hook(request, name, body = {}) {
  const response = await request.post(`${SIM}/sim/${name}`, { data: body });
  expect(response.status(), `/sim/${name}`).toBe(200);
}

async function simStatus(request) {
  return (await request.get(`${SIM}/sim/status`)).json();
}

function door(page) {
  return page.getByRole('article', { name: 'E2E Garage' }).getByRole('status').first();
}

// The platform's API with the page's session.
async function platformApi(page) {
  const { access_token: token } = await (await page.request.post('/api/auth/refresh')).json();
  const headers = { Authorization: `Bearer ${token}` };
  const get = async (path) => {
    const response = await page.request.get(`/api${path}`, { headers });
    expect(response.status(), path).toBe(200);
    return response.json();
  };
  const device = (await get('/devices')).items.find((d) => d.name === 'E2E Garage');
  return { get, id: device.id };
}

// The history read the board's log twice more: whatever it had to store, or to repeat, is stored.
async function logReadTwice(request) {
  const reads = async () => (await simStatus(request)).requests['/api/v1/log'] ?? 0;
  const before = await reads();
  await expect.poll(reads, { timeout: 25_000 }).toBeGreaterThanOrEqual(before + 2);
}

// Collects from now on: `names()` are the events stored since, the oldest first.
async function history(page) {
  await logReadTwice(page.request);
  const { get, id } = await platformApi(page);
  const all = async () => (await get(`/devices/${id}/events?size=100`)).items;
  const last = Math.max(0, ...(await all()).map((e) => e.id));
  const since = async () => (await all()).filter((e) => e.id > last).sort((a, b) => a.id - b.id);
  return { since, names: async () => (await since()).map((e) => e.event) };
}

// Those events, and still only those after the log is read again.
async function expectEvents(page, { names }, expected) {
  await expect.poll(names, { timeout: 25_000 }).toEqual(expected);
  await logReadTwice(page.request);
  expect(await names()).toEqual(expected);
}

test('a board without its token says its id and nothing else', async ({ request }) => {
  const health = await request.get(`${SIM}/api/v1/health`);
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: 'ok', id: 'garage-e2e001' });
  for (const path of ['state', 'log', 'info', 'settings']) {
    expect((await request.get(`${SIM}/api/v1/${path}`)).status(), path).toBe(401);
  }
});

// 2026-12-23: a board whose uptime fell behind while nobody could read it was taken for an old
// answer, and the platform kept showing the state of the night before.
test('a board whose clock fell behind while it was away is followed again', async ({ page }) => {
  test.setTimeout(150_000);
  await loginAsAdmin(page);
  await expect(door(page)).toHaveText('Closed');
  await expect
    .poll(async () => (await simStatus(page.request)).uptime_s, { timeout: 70_000 })
    .toBeGreaterThan(65); // there must be 60 s to lose
  const events = await history(page);

  await hook(page.request, 'offline', { seconds: 8 });
  const pressed = Date.now();
  await hook(page.request, 'button');
  await expect
    .poll(async () => (await simStatus(page.request)).position, { timeout: 6_000 })
    .toBe(1);
  await hook(page.request, 'uptime_lag', { seconds: 60 });

  await expect(door(page)).toHaveText('Open', { timeout: 25_000 });
  await expectEvents(page, events, ['door_opening', 'door_open', 'clock_set']);
  const [opening, , clock] = await events.since();
  expect(Math.abs(Date.parse(opening.at) - pressed)).toBeLessThan(5_000);
  expect(clock.value).toBeGreaterThanOrEqual(55);
  expect(clock.value).toBeLessThanOrEqual(65);

  // And it is still followed.
  await hook(page.request, 'button');
  await expect(door(page)).toHaveText('Closed');
});

for (const [title, repeated] of [
  ['a restarted board', false],
  ['a restarted board that repeats its boot_id', true],
]) {
  test(`${title} is followed, with the events of both runs once`, async ({ page }) => {
    test.setTimeout(150_000);
    await loginAsAdmin(page);
    await expect(door(page)).toHaveText('Closed');
    const events = await history(page);
    await hook(page.request, 'button');
    await expect(door(page)).toHaveText('Open');
    const before = ['door_opening', 'door_open'];
    await expect.poll(events.names, { timeout: 25_000 }).toEqual(before);

    if (repeated) await hook(page.request, 'boot_id');
    await hook(page.request, 'power_cycle');
    const boot = ['boot', 'door_open', 'wifi_up', 'clock_set'];
    await expect.poll(events.names, { timeout: 40_000 }).toEqual([...before, ...boot]);

    await hook(page.request, 'button');
    await expect(door(page)).toHaveText('Closed');
    await expectEvents(page, events, [...before, ...boot, 'door_closing', 'door_closed']);
  });
}

test('a token changed on the board shows, and entering it again solves it', async ({ page }) => {
  await loginAsAdmin(page);
  const { get, id } = await platformApi(page);
  const { token } = await get(`/devices/${id}/token`);
  const changed = await page.request.post(`${SIM}/api/v1/settings`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { token: 'e2e-changed-on-the-board' },
  });
  expect(changed.status()).toBe(200);

  const card = page.getByRole('article', { name: 'E2E Garage' });
  await expect(card.getByText('Token refused')).toBeVisible({ timeout: 25_000 });
  await expect(card.getByText('Online')).toBeVisible();

  await card.getByRole('link', { name: 'E2E Garage' }).click();
  const notice = page.getByRole('alert', { name: 'The device refuses its access token' });
  await expect(notice).toBeVisible();
  await notice.getByRole('link', { name: 'Enter the token again' }).click();
  await page.getByRole('button', { name: 'Change address or token' }).click();
  const dialog = page.getByRole('dialog', { name: 'Change address or token' });
  await dialog.getByLabel('Access token').fill('e2e-changed-on-the-board');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(dialog).toBeHidden();
  await expect(notice).toBeHidden({ timeout: 25_000 });
});
