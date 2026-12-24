import { expect, test } from '@playwright/test';

import { loginAsAdmin } from './helpers';

// The boards push their state to the server (the address for the boards) and the server reads them only at the
// heartbeat (HEARTBEAT_S 10 in the e2e stack). Uses the two simulators devices.spec.js adds (the spec
// files run in order, one worker).
const SIM = process.env.SIM_URL ?? 'http://localhost:8081';
const HEARTBEAT_MS = 10_000;

test.describe.configure({ mode: 'serial' });

async function hook(request, name, body = {}) {
  const response = await request.post(`${SIM}/sim/${name}`, { data: body });
  expect(response.status(), `/sim/${name}`).toBe(200);
}

// What the simulator saw: state reads by the server and pushes it sent.
async function simStatus(request) {
  const status = await (await request.get(`${SIM}/sim/status`)).json();
  return { reads: status.requests['/api/v1/state'] ?? 0, pushed: status.push.sent };
}

// "Light on, 1 min, 17 secs left" -> 77.
function seconds(text) {
  const min = /(\d+) mins?/.exec(text);
  const sec = /(\d+) secs?/.exec(text);
  return (min ? Number(min[1]) * 60 : 0) + (sec ? Number(sec[1]) : 0);
}

function door(page) {
  return page.getByRole('article', { name: 'E2E Garage' }).getByRole('status').first();
}

// Waits until the server has just read the board (a heartbeat), so the next seconds have none.
async function afterHeartbeat(request) {
  const { reads } = await simStatus(request);
  await expect
    .poll(async () => (await simStatus(request)).reads, { timeout: HEARTBEAT_MS + 5_000 })
    .toBeGreaterThan(reads);
}

test('a board added to the platform pushes to it and is read at the heartbeat', async ({
  page,
}) => {
  await loginAsAdmin(page);
  await page.goto('/devices');
  await page.getByRole('table').getByRole('link', { name: 'E2E Garage' }).click();
  const about = page.getByRole('region', { name: 'Information' });
  await expect(about.getByText('Push (heartbeat every 10 s)')).toBeVisible({ timeout: 20_000 });

  // About one read per heartbeat, not one per POLL_INTERVAL_S (1 s here).
  const before = await simStatus(page.request);
  await page.waitForTimeout(2 * HEARTBEAT_MS);
  const after = await simStatus(page.request);
  expect(after.reads - before.reads).toBeGreaterThanOrEqual(1);
  expect(after.reads - before.reads).toBeLessThanOrEqual(3);
});

test('a button press reaches the dashboard through push, sooner than the heartbeat', async ({
  page,
}) => {
  await loginAsAdmin(page);
  await expect(door(page)).toHaveText('Closed');
  await afterHeartbeat(page.request);
  const before = await simStatus(page.request);

  await hook(page.request, 'button');
  await expect(door(page)).not.toHaveText('Closed', { timeout: 3_000 });
  const after = await simStatus(page.request);
  expect(after.pushed).toBeGreaterThan(before.pushed);
  expect(after.reads).toBe(before.reads); // shown without the server reading the board

  await expect(door(page)).toHaveText('Open');
  await hook(page.request, 'button');
  await expect(door(page)).toHaveText('Closed');
});

test('a change whose push is lost shows at the next heartbeat', async ({ page }) => {
  await loginAsAdmin(page);
  await expect(door(page)).toHaveText('Closed');
  await hook(page.request, 'push_pause');
  try {
    const { pushed } = await simStatus(page.request);
    await hook(page.request, 'button');
    // The heartbeat read finds the new rev (at most HEARTBEAT_S later, plus the page's own refresh).
    await expect(door(page)).not.toHaveText('Closed', { timeout: HEARTBEAT_MS + 5_000 });
    expect((await simStatus(page.request)).pushed).toBe(pushed);
  } finally {
    await hook(page.request, 'push_resume');
  }
  await expect(door(page)).toHaveText('Open');
  await hook(page.request, 'button');
  await expect(door(page)).toHaveText('Closed');
  // Still pushing to this platform after the missed rev.
  await page
    .getByRole('article', { name: 'E2E Garage' })
    .getByRole('link', { name: 'E2E Garage' })
    .click();
  await expect(
    page.getByRole('region', { name: 'Information' }).getByText('Push (heartbeat every 10 s)'),
  ).toBeVisible({ timeout: 20_000 });
});

test('the light countdown moves between reads', async ({ page }) => {
  await loginAsAdmin(page);
  await page.goto('/devices');
  await page.getByRole('table').getByRole('link', { name: 'E2E Garage' }).click();
  const light = page.getByRole('region', { name: 'Light' });
  await light.getByRole('button', { name: 'Turn on' }).click();
  const countdown = light.getByText(/^Light on, .* left$/);
  await expect(countdown).toBeVisible();

  await afterHeartbeat(page.request);
  const { reads } = await simStatus(page.request);
  const first = seconds(await countdown.textContent());
  await page.waitForTimeout(5_000);
  const last = seconds(await countdown.textContent());
  expect((await simStatus(page.request)).reads).toBe(reads); // no read in those 5 s
  // Yet the countdown went down. Not an exact 5 s: each answer from the platform re-anchors it (a second
  // may repeat), and a push in between brings the simulator's own count, which runs at SIM_SPEED.
  expect(first - last).toBeGreaterThanOrEqual(3);

  await light.getByRole('button', { name: 'Turn off' }).click();
  await expect(light.getByText('Light off', { exact: true })).toBeVisible();
});

test('settings count the devices that push', async ({ page }) => {
  await loginAsAdmin(page);
  await page.getByRole('link', { name: 'Settings' }).click();
  const status = page.getByRole('region', { name: 'Platform status' });
  await status.getByRole('button', { name: 'Show more' }).click();
  await expect(status.getByText('2 of 2 devices push their state')).toBeVisible({
    timeout: 20_000,
  });
  await expect(
    status.getByText('Push with a heartbeat every 10 s; other devices every 1 s'),
  ).toBeVisible();
  await expect(
    page.getByRole('region', { name: 'Services' }).getByText('2 of 2 boards send their state'),
  ).toBeVisible();
});
