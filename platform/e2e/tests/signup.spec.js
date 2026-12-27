import { expect, test } from '@playwright/test';

import {
  approve,
  giveName,
  loginAsAdmin,
  loginWithCode,
  mailTo,
  reject,
  sentIds,
  setAccess,
  signUp,
  startLogin,
  uniqueEmail,
} from './helpers';

// Registration is closed in a new platform: each test opens it as it needs, and it closes again.
test.afterEach(() => setAccess({ otp: 'login' }));

const overview = (page) => page.getByRole('heading', { name: 'Overview', exact: true });

async function asAdmin(browser, action) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await loginAsAdmin(page);
  await action(page);
  await context.close();
}

test('nobody registers while it is closed', async ({ page }) => {
  await startLogin(page, uniqueEmail('closed'));

  await expect(page.getByRole('alert')).toHaveText('There is no account with this email.');
});

test('a person who registers waits, and gets in once approved', async ({ page, browser }) => {
  await setAccess({ otp: 'signup' });
  const email = uniqueEmail('signup');

  await signUp(page, email);
  // No session: the app asks to sign in, and asking again says the same.
  await page.goto('/');
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('heading', { name: 'Sign in or create an account' })).toBeVisible();
  await startLogin(page, email);
  await expect(page.getByRole('heading', { name: 'Waiting for approval' })).toBeVisible();

  const seen = await sentIds(page.request, email);
  await asAdmin(browser, async (admin) => {
    await expect(
      admin.getByRole('link', { name: 'Settings, 1 person is waiting for approval' }),
    ).toBeVisible();
    await approve(admin, email);
    await expect(admin.getByRole('link', { name: 'Settings', exact: true })).toBeVisible();
  });

  const { Subject: subject } = await mailTo(page.request, email, seen);
  expect(subject).toBe('You can use E2E App now');
  await loginWithCode(page, email);
  await giveName(page);
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible();
});

test('with registration and access, a person is in at once', async ({ page }) => {
  await setAccess({ otp: 'signup_access' });

  await loginWithCode(page, uniqueEmail('at-once'));
  await giveName(page);

  await page.reload();
  await expect(overview(page)).toBeVisible();
});

test('a rejected person can ask again', async ({ page, browser }) => {
  await setAccess({ otp: 'signup' });
  const email = uniqueEmail('rejected');
  await signUp(page, email);

  await asAdmin(browser, async (admin) => {
    await reject(admin, email);
    await expect(admin.getByRole('heading', { name: /^Waiting/ })).toHaveCount(0);
  });

  await signUp(page, email);
  await asAdmin(browser, (admin) => reject(admin, email));
});
