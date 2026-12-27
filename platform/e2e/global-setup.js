import { chromium, expect } from '@playwright/test';

import { ADMIN, fillNewPassword, FIRST_PASSWORD, loginWithPassword } from './tests/helpers.js';

// The password of ADMIN_PASSWORD only opens the setup of the first administrator. Complete it once here
// so every spec finds the admin in the same state, with the password chosen in it.
export default async function globalSetup(config) {
  const { baseURL } = config.projects[0].use;
  const browser = await chromium.launch();
  const page = await browser.newPage({ baseURL });
  await loginWithPassword(page, ADMIN.email, FIRST_PASSWORD);
  await expect(page.getByRole('heading', { name: 'Set up your account' })).toBeVisible();
  await page.getByLabel('First name').fill('Ada');
  await page.getByLabel('Last name').fill('Admin');
  await fillNewPassword(page, ADMIN.password);
  await page.getByRole('button', { name: 'Save and sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  await browser.close();
}
