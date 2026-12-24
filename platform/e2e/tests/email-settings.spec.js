import { expect, test } from '@playwright/test';

import {
  createUser,
  loginAsAdmin,
  mailTo,
  sentIds,
  startLogin,
  uniqueEmail,
  ADMIN,
} from './helpers';

// The stack's SMTP_* variables were imported on its first start; every test puts them back (one
// database for the whole suite).
const SEEDED = {
  host: 'mailpit',
  port: 1025,
  security: 'none',
  username: '',
  password: '',
  subject_prefix: '',
};

// The form is in a dialog: it is opened again after saving and after a reload.
async function openForm(page) {
  await page.getByRole('button', { name: 'Edit email' }).click();
  const form = page.getByRole('form', { name: 'Email' });
  await expect(form.getByRole('textbox', { name: 'Server' })).toHaveValue(/./);
  return form;
}

async function openEmail(page) {
  await loginAsAdmin(page);
  await page.goto('/settings');
  return openForm(page);
}

let seededSender;

test.afterEach(async ({ request }) => {
  const { access_token: token } = await (
    await request.post('/api/auth/login/verify', { data: ADMIN })
  ).json();
  const response = await request.put('/api/settings/email', {
    data: { ...SEEDED, sender: seededSender },
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(response.status(), 'the seeded email settings are back').toBe(200);
});

test('an admin changes the sender and the start of the subject, tests it, and a code arrives with both', async ({
  page,
  browser,
}) => {
  const email = uniqueEmail('mail');
  const form = await openEmail(page);
  seededSender = await form.getByRole('textbox', { name: 'Sender' }).inputValue();
  await expect(form.getByRole('textbox', { name: 'Port' })).toHaveValue('1025');
  await expect(form.getByRole('radio', { name: 'None' })).toBeChecked();

  await form.getByRole('textbox', { name: 'Sender' }).fill('Casa Piñeiro <casa@example.com>');
  await form.getByRole('textbox', { name: 'Start of the subject' }).fill('[nexus-home]');
  let seen = await sentIds(page.request, ADMIN.email);
  await form.getByRole('button', { name: 'Send test email' }).click();
  await expect(form.getByRole('status')).toHaveText(`Sent to ${ADMIN.email}. Check your inbox.`);
  const tried = await mailTo(page.request, ADMIN.email, seen);
  expect(tried.Subject).toBe('[nexus-home] Test email from E2E App');
  expect(tried.From).toMatchObject({ Name: 'Casa Piñeiro', Address: 'casa@example.com' });

  await form.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Email settings saved.')).toBeVisible();
  await expect(form).toHaveCount(0);
  await page.reload();
  await openForm(page);
  await expect(form.getByRole('textbox', { name: 'Sender' })).toHaveValue(
    'Casa Piñeiro <casa@example.com>',
  );

  await createUser(page, { email });
  const context = await browser.newContext();
  const visitor = await context.newPage();
  seen = await sentIds(page.request, email);
  await startLogin(visitor, email);
  const code = await mailTo(page.request, email, seen);
  expect(code.Subject).toMatch(/^\[nexus-home\] .*\b\d{6}\b/);
  expect(code.From.Address).toBe('casa@example.com');
  await context.close();
});

test('a wrong server is explained before it is saved', async ({ page }) => {
  const form = await openEmail(page);
  seededSender = await form.getByRole('textbox', { name: 'Sender' }).inputValue();

  await form.getByRole('textbox', { name: 'Server' }).fill('nope.invalid');
  await form.getByRole('button', { name: 'Send test email' }).click();

  await expect(form.getByRole('alert')).toHaveText(/The server did not answer/);
  await page.reload();
  await openForm(page);
  await expect(form.getByRole('textbox', { name: 'Server' })).toHaveValue('mailpit');
});
