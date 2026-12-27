import { expect, test } from '@playwright/test';

import {
  activate,
  choosePassword,
  createUser,
  linkTo,
  loginAsAdmin,
  loginWithPassword,
  openUser,
  sentIds,
  setAccess,
  startLogin,
  uniqueEmail,
} from './helpers';

const PASSWORD = 'e2e-account-password-1';
const overview = (page) => page.getByRole('heading', { name: 'Overview', exact: true });

async function visitor(browser) {
  const context = await browser.newContext();
  return context.newPage();
}

test.beforeEach(({ page }) => loginAsAdmin(page));

test('a person chooses their password from the email, once', async ({ page, browser }) => {
  const email = uniqueEmail('activation');
  await createUser(page, { email, method: 'Password' });
  await expect(await openUser(page, email)).toContainText('Not finished');

  const person = await visitor(browser);
  await startLogin(person, email);
  await expect(person.getByRole('alert')).toContainText('This account has no password yet.');

  const link = await linkTo(person.request, email);
  await choosePassword(person, link, PASSWORD);
  await expect(overview(person)).toBeVisible();
  await expect(await openUser(page, email)).not.toContainText('Not finished');

  const another = await visitor(browser);
  await choosePassword(another, link, 'e2e-somebody-else-1');
  await expect(another.getByRole('heading', { name: 'This link no longer works' })).toBeVisible();
  await another.getByRole('link', { name: 'Go to sign in' }).click();
  await loginWithPassword(another, email, PASSWORD);
  await expect(overview(another)).toBeVisible();
});

test('the token of the link leaves the address, and the new session replaces the open one', async ({
  page,
}) => {
  const email = uniqueEmail('replaces');
  await createUser(page, { email, method: 'Password' });

  await page.goto(await linkTo(page.request, email));
  await expect(page.getByRole('heading', { name: 'Choose your password' })).toBeVisible();
  await expect(page).toHaveURL(/\/activate$/);
  await page.getByRole('textbox', { name: 'New password', exact: true }).fill(PASSWORD);
  await page.getByRole('textbox', { name: 'Repeat the new password' }).fill(PASSWORD);
  await page.getByRole('button', { name: 'Save and sign in' }).click();
  await expect(overview(page)).toBeVisible();

  await page.goto('/profile');
  await expect(page.getByText(email)).toBeVisible();
});

test('a new password closes the sessions of the old one', async ({ page, browser }) => {
  const email = uniqueEmail('sessions');
  await createUser(page, { email, method: 'Password', password: PASSWORD });
  const person = await visitor(browser);
  await loginWithPassword(person, email, PASSWORD);
  await expect(overview(person)).toBeVisible();

  const seen = await sentIds(page.request, email);
  await openUser(page, email);
  await page.getByRole('button', { name: `Actions for ${email}` }).click();
  await page.getByRole('menuitem', { name: 'Send link to choose a password' }).click();
  await expect(page.getByText(`Link sent to ${email}.`)).toBeVisible();
  await activate(browser, email, 'e2e-another-password-1', seen);

  await person.reload();
  await expect(person).toHaveURL(/\/login$/);
  await loginWithPassword(person, email, PASSWORD);
  await expect(person.getByRole('alert')).toHaveText('The code or password is not correct.');
});

test('a way to sign in that is turned off says so on the sign-in page', async ({
  page,
  browser,
}) => {
  const email = uniqueEmail('off');
  await createUser(page, { email });
  await page.goto('/settings');
  await page.getByRole('link', { name: 'Ways to sign in' }).click();
  const codes = page.getByRole('checkbox', { name: 'Sign in, Code by email' });
  await expect(codes).toBeChecked();

  try {
    await codes.click();
    const dialog = page.getByRole('dialog', { name: 'Turn off' });
    await dialog.getByRole('button', { name: 'Turn off' }).click();
    await expect(dialog).toBeHidden();
    await expect(codes).not.toBeChecked();

    const person = await visitor(browser);
    await startLogin(person, email);
    await expect(person.getByRole('alert')).toHaveText(
      'The way this account signs in is turned off. Ask an administrator.',
    );
  } finally {
    await setAccess({ otp: 'login' });
  }
});

test('the only way the administrators have to sign in cannot be turned off', async ({ page }) => {
  await page.goto('/settings/access');
  await page.getByRole('checkbox', { name: 'Sign in, Password' }).click();
  const dialog = page.getByRole('dialog', { name: 'Turn off' });
  await dialog.getByRole('button', { name: 'Turn off' }).click();

  await expect(dialog.getByRole('alert')).toHaveText(
    'At least one administrator able to sign in must remain.',
  );
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('checkbox', { name: 'Sign in, Password' })).toBeChecked();
});
