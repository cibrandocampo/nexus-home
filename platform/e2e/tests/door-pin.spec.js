import { expect, test } from '@playwright/test';

import {
  createUser,
  loginAsAdmin,
  loginWithCode,
  loginWithPassword,
  logout,
  newCode,
  newPin,
  openWithPin,
  sentIds,
  uniqueEmail,
} from './helpers';

// The PIN asked before opening the door, with accounts of its own on the board "E2E Garage" that
// devices.spec.js added. The door is left closed: later specs use the same board.
const PASSWORD = 'e2e-door-pin-user-1';

const card = (page) => page.getByRole('article', { name: 'E2E Garage' });
const door = (page) => card(page).getByRole('status').first();
const overview = (page) => page.getByRole('heading', { name: 'Overview', exact: true });

async function account(page, tag, options) {
  const email = uniqueEmail(tag);
  await loginAsAdmin(page);
  await createUser(page, { email, first: 'Uxía', last: 'Door', ...options });
  await logout(page);
  return email;
}

async function askToOpen(page) {
  await expect(door(page)).toHaveText('Closed');
  await card(page).getByRole('button', { name: 'Open', exact: true }).click();
  return page.getByRole('dialog', { name: 'Open the door of E2E Garage?' });
}

async function closeAgain(page) {
  await expect(door(page)).toHaveText('Open');
  await card(page).getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Close the door' }).click();
  await expect(door(page)).toHaveText('Closed');
}

test('a user creates a PIN from the door, blocks it and changes it with the password', async ({
  page,
}) => {
  const email = await account(page, 'pin-password', { method: 'Password', password: PASSWORD });
  await loginWithPassword(page, email, PASSWORD);
  await expect(overview(page)).toBeVisible();

  let dialog = await askToOpen(page);
  await expect(dialog.getByText(/^Create a PIN of 4 digits/)).toBeVisible();
  await openWithPin(dialog, '4071');
  await expect(dialog).toBeHidden();
  await closeAgain(page);

  dialog = await askToOpen(page);
  const field = dialog.getByLabel('PIN', { exact: true });
  for (const left of ['4 attempts', '3 attempts', '2 attempts', '1 attempt']) {
    await field.pressSequentially('9999');
    await expect(dialog.getByText(`Wrong PIN. ${left} left.`)).toBeVisible();
    await expect(field).toBeFocused();
  }
  await field.pressSequentially('9999');
  await expect(dialog.getByText(/^Your PIN is blocked/)).toBeVisible();
  await expect(door(page)).toHaveText('Closed');

  await newPin(dialog, '5082');
  await dialog.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await dialog.getByRole('button', { name: 'Save PIN' }).click();
  await expect(dialog.getByText(/^PIN saved\. Enter it/)).toBeVisible();
  await openWithPin(dialog, '5082');
  await expect(dialog).toBeHidden();
  await closeAgain(page);
});

test('an account with codes changes its PIN from the profile with one', async ({ page }) => {
  const email = await account(page, 'pin-code');
  await loginWithCode(page, email);
  await expect(overview(page)).toBeVisible();
  await page.goto('/profile');

  await page.getByRole('button', { name: 'Create', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'PIN to open the door' });
  await newPin(dialog, '4071');
  await expect(page.getByText('PIN saved.')).toBeVisible();

  await page.getByRole('button', { name: 'Change', exact: true }).click();
  await newPin(dialog, '5082');
  const seen = await sentIds(page.request, email);
  await dialog.getByRole('button', { name: 'Send me a code' }).click();
  await dialog.getByLabel('Code').fill(await newCode(page.request, email, seen));
  await dialog.getByRole('button', { name: 'Save PIN' }).click();
  await expect(dialog).toBeHidden();

  await page.goto('/');
  const opening = await askToOpen(page);
  await openWithPin(opening, '5082');
  await expect(opening).toBeHidden();
  await closeAgain(page);
});
