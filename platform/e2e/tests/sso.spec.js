import { expect, test } from '@playwright/test';

import {
  approve,
  createUser,
  giveName,
  loginAsAdmin,
  logout,
  mailTo,
  newCode,
  newPin,
  openUser,
  sentIds,
  setAccess,
  setNasDown,
  signInAtNas,
  startLogin,
  uniqueEmail,
} from './helpers';

// Signing in with the NAS, played by dev/oidc_provider. Everybody here is somebody new.
const PASSWORD = 'e2e-before-the-nas-1';
const LEVEL = 'signup'; // as it comes: registers, and an administrator approves

const button = (page) => page.getByRole('link', { name: 'Sign in with Synology' });
const overview = (page) => page.getByRole('heading', { name: 'Overview', exact: true });
const waiting = (page) => page.getByRole('heading', { name: 'Waiting for approval' });
const linking = (page) => page.getByRole('heading', { name: 'You already have an account' });

function person(tag) {
  const email = uniqueEmail(tag);
  return { email, username: email.split('@')[0] };
}

// An account that exists before its person tries the NAS.
async function account(page, tag, options) {
  const who = person(tag);
  await loginAsAdmin(page);
  await createUser(page, { email: who.email, ...options });
  await logout(page);
  return who;
}

// Leaves the platform and the NAS as the other specs expect them, whatever happened.
test.beforeEach(async ({ request }) => {
  await setNasDown(request, false);
  await setAccess({ sso: LEVEL });
});
test.afterAll(async ({ request }) => {
  await setNasDown(request, false);
  await setAccess({ sso: LEVEL });
});

test('a new person waits until an administrator approves, then enters', async ({
  page,
  browser,
}) => {
  const who = person('nas-new');
  await signInAtNas(page, who);
  await expect(waiting(page)).toBeVisible();
  await expect(page).toHaveURL('/login'); // the result does not stay in the address
  await page.getByRole('button', { name: 'Back' }).click();
  await signInAtNas(page, who); // asking again changes nothing
  await expect(waiting(page)).toBeVisible();

  const seen = await sentIds(page.request, who.email);
  const office = await browser.newContext();
  const admin = await office.newPage();
  await loginAsAdmin(admin);
  await admin.goto('/settings/users');
  await expect(admin.getByRole('listitem').filter({ hasText: who.email })).toContainText(
    `SSO, as ${who.username}`,
  );
  await approve(admin, who.email);
  await expect(await openUser(admin, who.email)).toContainText(`SSO, as ${who.username}`);
  await office.close();
  await mailTo(page.request, who.email, seen);

  await signInAtNas(page, who);
  await giveName(page);
  await page.reload();
  await expect(overview(page)).toBeVisible();
});

test('with registration and access, a new person enters at once', async ({ page }) => {
  await setAccess({ sso: 'signup_access' });

  await signInAtNas(page, person('nas-access'));

  await giveName(page);
});

test('without registration, a person without an account is told so', async ({ page }) => {
  await setAccess({ sso: 'login' });

  await signInAtNas(page, person('nas-nobody'));

  await expect(page.getByRole('alert')).toHaveText(
    'There is no account here for that Synology account. Ask an administrator.',
  );
  await expect(page).toHaveURL('/login');
});

test('an account with a password is linked with it, and then only uses the NAS', async ({
  page,
}) => {
  const who = await account(page, 'nas-password', { method: 'Password', password: PASSWORD });

  await signInAtNas(page, who);
  await expect(linking(page)).toBeVisible();
  const password = page.getByRole('textbox', { name: 'Password', exact: true });
  await password.fill('not this one');
  await page.getByRole('button', { name: 'Link and sign in' }).click();
  await expect(page.getByRole('alert')).toHaveText('The code or password is not correct.');
  await password.fill(PASSWORD);
  await page.getByRole('button', { name: 'Link and sign in' }).click();
  await expect(overview(page)).toBeVisible(); // the same account: it has its name already

  await logout(page);
  await startLogin(page, who.email);
  await expect(page.getByRole('alert')).toHaveText(
    'That account signs in with Synology: use its button.',
  );
  await signInAtNas(page, who);
  await expect(overview(page)).toBeVisible();
});

test('an account with codes is linked with one, and changes its door PIN with another', async ({
  page,
}) => {
  const who = await account(page, 'nas-code');
  let seen = await sentIds(page.request, who.email);

  await signInAtNas(page, who);
  await expect(linking(page)).toBeVisible();
  await page.getByLabel('Code digit 1 of 6').click();
  await page.keyboard.type(await newCode(page.request, who.email, seen));
  await page.getByRole('button', { name: 'Link and sign in' }).click();
  await expect(overview(page)).toBeVisible();

  await page.goto('/profile');
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'PIN to open the door' });
  await newPin(dialog, '4071');
  await expect(page.getByText('PIN saved.')).toBeVisible();
  await page.getByRole('button', { name: 'Change', exact: true }).click();
  await newPin(dialog, '5082');
  seen = await sentIds(page.request, who.email);
  await dialog.getByRole('button', { name: 'Send me a code' }).click();
  await dialog.getByLabel('Code').fill(await newCode(page.request, who.email, seen));
  await dialog.getByRole('button', { name: 'Save PIN' }).click();
  await expect(dialog).toBeHidden();
});

test('with the NAS down, the sign-in page says so', async ({ page, request }) => {
  await setNasDown(request, true);
  await page.goto('/login');

  await button(page).click();

  await expect(page.getByRole('alert')).toHaveText(
    'Synology is not available right now. Try again in a while.',
  );
});

test('giving up at the NAS comes back to the sign-in page', async ({ page }) => {
  await page.goto('/login');
  await button(page).click();

  await page.getByRole('button', { name: 'Cancel' }).click();

  await expect(page.getByRole('alert')).toHaveText(
    'We could not sign you in with Synology. Try again.',
  );
  await expect(button(page)).toBeVisible();
});
