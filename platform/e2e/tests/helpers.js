import { expect, request } from '@playwright/test';

// The one of ADMIN_PASSWORD: it only opens the first setup (global-setup.js), where the administrator
// chooses theirs.
export const FIRST_PASSWORD = process.env.ADMIN_PASSWORD ?? 'e2e-admin-password-1';
export const ADMIN = {
  email: process.env.ADMIN_EMAIL ?? 'admin@example.com',
  password: 'e2e-chosen-password-1',
};
const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:8025';
// The fake NAS (dev/oidc_provider/server.py): anyone signs in there as anyone.
const NAS = process.env.OIDC_URL ?? 'http://localhost:19000';

// Every spec works with its own accounts, so specs never depend on each other's data.
export function uniqueEmail(tag) {
  const suffix = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
  return `e2e-${tag}-${suffix}@example.com`;
}

async function messagesTo(request, email) {
  const response = await request.get(`${MAILPIT}/api/v1/search`, {
    params: { query: `to:"${email}"` },
  });
  expect(response.status(), 'Mailpit search').toBe(200);
  return (await response.json()).messages;
}

// Ids of the emails already sent to `email`; pass them to `newCode` to wait for the next one.
export async function sentIds(request, email) {
  return new Set((await messagesTo(request, email)).map((message) => message.ID));
}

// Waits (polling Mailpit, no fixed sleep) for an email to `email` not in `seen`, returns its code.
export async function newCode(request, email, seen) {
  let code;
  await expect
    .poll(
      async () => {
        const fresh = (await messagesTo(request, email)).find((m) => !seen.has(m.ID));
        code = fresh?.Subject.match(/\b(\d{6})\b/)?.[1];
        return code;
      },
      { message: `a sign-in code for ${email}`, timeout: 15_000 },
    )
    .toBeTruthy();
  return code;
}

// The next email to `email` not in `seen`, as Mailpit lists it (Subject, From).
export async function mailTo(request, email, seen) {
  let mail;
  await expect
    .poll(async () => (mail = (await messagesTo(request, email)).find((m) => !seen.has(m.ID))), {
      message: `an email to ${email}`,
      timeout: 15_000,
    })
    .toBeTruthy();
  return mail;
}

// The next link to choose a password sent to `email`.
export async function linkTo(request, email, seen = new Set()) {
  const { ID } = await mailTo(request, email, seen);
  const { Text } = await (await request.get(`${MAILPIT}/api/v1/message/${ID}`)).json();
  return Text.match(/https?:\/\/\S+\/activate#\S+/)[0];
}

export async function fillNewPassword(page, password) {
  await page.getByRole('textbox', { name: 'New password', exact: true }).fill(password);
  await page.getByRole('textbox', { name: 'Repeat the new password' }).fill(password);
}

// Opens a link to choose a password and sends one: the person is in, or is told why not.
export async function choosePassword(page, link, password) {
  await page.goto(link);
  await fillNewPassword(page, password);
  await page.getByRole('button', { name: 'Save and sign in' }).click();
}

// The person of `email` chooses their password from the email, in a browser of their own.
export async function activate(browser, email, password, seen) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await choosePassword(page, await linkTo(page.request, email, seen), password);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  await context.close();
}

// What each way to sign in allows, changed by the administrator: { sso, otp, password } levels. In a
// context of its own: `page.request` would leave the administrator signed in on the page.
export async function setAccess(levels) {
  const context = await request.newContext({ baseURL: process.env.BASE_URL });
  const { access_token: token } = await (
    await context.post('/api/auth/login/verify', { data: ADMIN })
  ).json();
  const response = await context.patch('/api/settings/access', {
    data: levels,
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(response.status(), 'the ways to sign in').toBe(200);
  await context.dispose();
}

// Goes to the NAS from the sign-in page's button and signs in there.
export async function signInAtNas(page, { username, email }) {
  await page.goto('/login');
  await page.getByRole('link', { name: 'Sign in with Synology' }).click();
  await expect(page.getByRole('heading', { name: 'Fake NAS sign-in' })).toBeVisible();
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Email').fill(email);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

// While down, the NAS answers nothing but errors.
export async function setNasDown(request, down) {
  const response = await request.post(`${NAS}/control`, { data: { down } });
  expect(response.status(), 'the fake NAS').toBe(200);
}

export async function startLogin(page, email) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByRole('button', { name: 'Continue' }).click();
}

export async function enterCode(page, code) {
  await page.getByLabel('Code digit 1 of 6').click();
  await page.keyboard.type(code);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

// Sign in (or sign up) with an emailed code.
export async function loginWithCode(page, email) {
  const seen = await sentIds(page.request, email);
  await startLogin(page, email);
  await expect(page.getByText('We have sent a 6-digit code to')).toBeVisible();
  await enterCode(page, await newCode(page.request, email, seen));
}

export async function loginWithPassword(page, email, password) {
  await startLogin(page, email);
  await page.getByRole('textbox', { name: 'Password', exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

export async function loginAsAdmin(page) {
  await loginWithPassword(page, ADMIN.email, ADMIN.password);
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
}

// A person registers and waits for approval. Needs registration on (setAccess); whoever is left
// waiting changes the name of the administrators' Settings tab: approve or reject them.
export async function signUp(page, email) {
  await loginWithCode(page, email);
  await expect(page.getByRole('heading', { name: 'Waiting for approval' })).toBeVisible();
}

// The first time in, an account without a name gives it.
export async function giveName(page, { first = 'Ana', last = 'Pérez' } = {}) {
  await expect(page.getByRole('heading', { name: 'Welcome!' })).toBeVisible();
  await page.getByLabel('First name').fill(first);
  await page.getByLabel('Last name').fill(last);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
}

export async function logout(page) {
  await page.goto('/profile');
  await page.getByRole('button', { name: 'Log out' }).click();
  await expect(page.getByRole('heading', { name: /^Sign in/ })).toBeVisible();
}

// The admin's users page, filtered to one account.
export async function openUser(page, email) {
  await page.goto('/settings/users');
  await page.getByRole('textbox', { name: 'Search' }).fill(email);
  const row = page.getByRole('row', { name: new RegExp(email.replace(/[.+]/g, '\\$&')) });
  await expect(row).toBeVisible();
  return row;
}

// Creates an account from the admin's users page (the page must be signed in as an admin). With
// `password`, its person has chosen it already.
export async function createUser(
  page,
  { email, first = 'Uxía', last = 'Pérez', role, method, password },
) {
  await page.goto('/settings/users');
  await page.getByRole('button', { name: 'New user' }).click();
  const dialog = page.getByRole('dialog', { name: 'New user' });
  await dialog.getByLabel('Email').fill(email);
  await dialog.getByLabel('First name').fill(first);
  await dialog.getByLabel('Last name').fill(last);
  if (role) {
    await dialog.getByRole('combobox', { name: 'Role' }).click();
    await page.getByRole('option', { name: role, exact: true }).click();
  }
  if (method) {
    await dialog.getByRole('combobox', { name: 'Sign-in method' }).click();
    await page.getByRole('option', { name: method, exact: true }).click();
  }
  await dialog.getByRole('button', { name: 'Create user' }).click();
  if (method !== 'Password') {
    await expect(page.getByText('User created.')).toBeVisible();
    return;
  }
  await expect(
    page.getByText(`Saved. ${email} will get a link to choose a password.`),
  ).toBeVisible();
  if (password) await activate(page.context().browser(), email, password);
}

// What the administrator answers to a person who waits (`page` signed in as an admin).
export async function approve(page, email) {
  await page.goto('/settings/users');
  await page.getByRole('button', { name: `Approve ${email}` }).click();
  await expect(page.getByText(`${email} can sign in now.`)).toBeVisible();
}

export async function reject(page, email) {
  await page.goto('/settings/users');
  await page.getByRole('button', { name: `Reject ${email}` }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Reject' }).click();
  await expect(page.getByText(`Request from ${email} rejected.`)).toBeVisible();
}

// In the dialog that opens a door: types `pin`, creating it first when the account has none.
export async function openWithPin(dialog, pin) {
  const asked = dialog.getByLabel('PIN', { exact: true });
  const chosen = dialog.getByLabel('New PIN', { exact: true });
  await expect(asked.or(chosen)).toBeFocused();
  if (await chosen.isVisible()) {
    await newPin(dialog, pin);
    await expect(dialog.getByText(/^PIN saved\. Enter it/)).toBeVisible();
  }
  await asked.pressSequentially(pin);
}

// Types a new PIN twice.
export async function newPin(dialog, pin) {
  await dialog.getByLabel('New PIN', { exact: true }).pressSequentially(pin);
  await dialog.getByLabel('New PIN again').pressSequentially(pin);
}
