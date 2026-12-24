import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import { AppRoutes } from '../../App';
import { renderWithProviders } from '../../test/render';
import { apiError, emailSettings, makeUser, server, withSession } from '../../test/server';

const SAVED = emailSettings({
  host: 'smtp.mail.test',
  port: 587,
  username: 'mailer',
  sender: 'nexusHome <no-reply@mail.test>',
  subject_prefix: '[nexus-home]',
  password_set: true,
});
// What the form sends when nothing was touched: no password, so the stored one stays.
const BODY = {
  host: 'smtp.mail.test',
  port: 587,
  security: 'starttls',
  username: 'mailer',
  sender: 'nexusHome <no-reply@mail.test>',
  subject_prefix: '[nexus-home]',
};

// The settings page with `settings` stored; returns the bodies the API received.
async function open(settings = SAVED, user = {}) {
  const sent = { saved: [], tested: [] };
  server.use(
    withSession(makeUser({ role: 'admin', auth_method: 'password', ...user })),
    http.get('/api/settings/email', () => HttpResponse.json(settings)),
    http.put('/api/settings/email', async ({ request }) => {
      const body = await request.json();
      sent.saved.push(body);
      const { password, ...values } = body;
      const set = password === undefined ? settings.password_set : password !== '';
      return HttpResponse.json({ ...settings, ...values, password_set: set });
    }),
    http.post('/api/settings/email/test', async ({ request }) => {
      sent.tested.push(await request.json());
      return HttpResponse.json({ ok: true });
    }),
  );
  renderWithProviders(<AppRoutes />, { route: '/settings' });
  await userEvent.click(await screen.findByRole('button', { name: 'Edit email' }));
  await screen.findByRole('form', { name: 'Email' });
  return sent;
}

const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
// The dialog's own region for results; the page has none of its own.
const results = () => screen.getAllByRole('status');
const field = (name) => screen.getByRole('textbox', { name });
const password = () => screen.getByLabelText('Password');
const press = (name) => userEvent.click(screen.getByRole('button', { name }));
async function type(input, text) {
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text.replace(/[[{]/g, '$&$&'));
}

const failTest = (body, status = 400) =>
  server.use(
    http.post('/api/settings/email/test', () => HttpResponse.json({ error: body }, { status })),
  );

describe('email dialog', () => {
  it('shows what is stored, without the password', async () => {
    await open();

    expect(field('Server')).toHaveValue('smtp.mail.test');
    expect(field('Port')).toHaveValue('587');
    expect(screen.getByRole('radio', { name: 'STARTTLS' })).toBeChecked();
    expect(field('User')).toHaveValue('mailer');
    expect(password()).toHaveValue('');
    expect(password()).toHaveAttribute('placeholder', 'Saved');
    // The browser must not fill in the admin's own account.
    expect(password()).toHaveAttribute('autocomplete', 'new-password');
    expect(field('Sender')).toHaveValue('nexusHome <no-reply@mail.test>');
    expect(field('Start of the subject')).toHaveValue('[nexus-home]');
  });

  it('saves the start of the subject and keeps the stored password', async () => {
    const sent = await open();

    await type(field('Start of the subject'), ' [casa] ');
    await press('Save changes');

    expect(await screen.findByText('Email settings saved.')).toBeInTheDocument();
    expect(sent.saved).toEqual([{ ...BODY, subject_prefix: '[casa]' }]);
    await closed();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Edit email' })).toHaveFocus());
    await press('Edit email'); // what was saved, not what was there before
    expect(field('Start of the subject')).toHaveValue('[casa]');
    expect(password()).toHaveAttribute('placeholder', 'Saved');
  });

  it('sets everything up from an empty form', async () => {
    const sent = await open(emailSettings());

    expect(screen.queryByRole('button', { name: /saved password/ })).not.toBeInTheDocument();
    await type(field('Server'), 'smtp.new.test');
    await userEvent.click(screen.getByRole('radio', { name: 'SSL/TLS' }));
    expect(field('Port')).toHaveValue('465');
    await type(field('User'), 'me');
    await userEvent.type(password(), 'typed secret');
    await type(field('Sender'), 'me@new.test');
    await press('Save changes');

    await screen.findByText('Email settings saved.');
    expect(sent.saved).toEqual([
      {
        host: 'smtp.new.test',
        port: 465,
        security: 'ssl',
        username: 'me',
        password: 'typed secret',
        sender: 'me@new.test',
        subject_prefix: '',
      },
    ]);
    await closed();
    expect(screen.getByText('smtp.new.test')).toBeInTheDocument(); // the row says it at once
    await press('Edit email');
    expect(password()).toHaveValue('');
  });

  it('proposes the usual port, never over a port of your own', async () => {
    await open();
    const choose = (name) => userEvent.click(screen.getByRole('radio', { name }));

    await choose('SSL/TLS');
    expect(field('Port')).toHaveValue('465');
    await choose('None');
    expect(field('Port')).toHaveValue('465');
    await choose('STARTTLS');
    expect(field('Port')).toHaveValue('587');
    await type(field('Port'), '2525');
    await choose('SSL/TLS');
    expect(field('Port')).toHaveValue('2525');
  });

  it('asks for the password again when the server changes', async () => {
    const sent = await open();

    await type(field('Server'), 'other.test');
    expect(password()).not.toHaveAttribute('placeholder');
    expect(screen.getByText(/Type the password again for a different server/)).toBeInTheDocument();
    await press('Save changes');

    expect(await screen.findByText('Type the password again.')).toBeInTheDocument();
    expect(password()).toHaveFocus();
    expect(sent.saved).toEqual([]);

    await userEvent.type(password(), 'typed');
    await press('Save changes');
    await screen.findByText('Email settings saved.');
    expect(sent.saved).toEqual([{ ...BODY, host: 'other.test', password: 'typed' }]);
  });

  it('changes the server freely when no password is stored', async () => {
    const sent = await open({ ...SAVED, username: '', password_set: false });

    await type(field('Server'), 'mailpit');
    await press('Save changes');

    await screen.findByText('Email settings saved.');
    expect(sent.saved).toEqual([{ ...BODY, host: 'mailpit', username: '' }]);
  });

  it('removes the stored password, or keeps it after all', async () => {
    const sent = await open();

    await press('Remove the saved password');
    expect(screen.getByText('It will be removed when you save.')).toBeInTheDocument();
    await press('Keep it');
    expect(password()).toHaveAttribute('placeholder', 'Saved');
    await press('Remove the saved password');
    await press('Save changes');

    await screen.findByText('Email settings saved.');
    expect(sent.saved).toEqual([{ ...BODY, password: '' }]);
  });

  it('removes the password with its user, and wants a user for a password', async () => {
    const sent = await open();

    await type(field('User'), '');
    expect(password()).not.toHaveAttribute('placeholder');
    expect(screen.getByText('It will be removed when you save.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Keep it' })).not.toBeInTheDocument();
    await userEvent.type(password(), 'typed');
    await press('Save changes');
    expect(await screen.findByText('Enter the user this password belongs to.')).toBeInTheDocument();
    expect(field('User')).toHaveFocus();

    await userEvent.clear(password());
    await press('Save changes');
    await screen.findByText('Email settings saved.');
    expect(sent.saved).toEqual([{ ...BODY, username: '', password: '' }]);
  });

  it('turns email off with an empty server, whatever the rest says', async () => {
    const sent = await open();

    await type(field('Server'), '');
    await type(field('Sender'), '');
    await press('Save changes');

    await screen.findByText('Email settings saved.');
    expect(sent.saved).toEqual([{ ...BODY, host: '', sender: '' }]);
  });

  it('says when the stored password can no longer be read', async () => {
    const sent = await open({ ...SAVED, password_unreadable: true });

    expect(within(screen.getByRole('dialog')).getByText(/can no longer be read/)).toBeVisible();
    await press('Save changes');
    expect(await screen.findByText('Type the password again.')).toBeInTheDocument();
    expect(sent.saved).toEqual([]);
  });

  it('checks the port and the sender before asking', async () => {
    const sent = await open();

    await type(field('Port'), '');
    await type(field('Sender'), '');
    await press('Save changes');

    expect(await screen.findByText('Enter a port from 1 to 65535.')).toBeInTheDocument();
    expect(screen.getByText('Enter an address such as name@example.com.')).toBeInTheDocument();
    expect(field('Port')).toHaveFocus();
    expect(sent.saved).toEqual([]);
  });

  it('shows on each field what the platform refused', async () => {
    await open();
    server.use(
      http.put('/api/settings/email', () =>
        HttpResponse.json(
          {
            error: {
              code: 'validation_error',
              message: 'Invalid request',
              details: [
                { loc: ['body', 'host'], message: 'x' },
                { loc: ['body', 'subject_prefix'], message: 'x' },
                { loc: ['body', 'security'], message: 'x' },
              ],
            },
          },
          { status: 422 },
        ),
      ),
    );

    await press('Save changes');

    expect(await screen.findByText(/without http/)).toBeInTheDocument();
    expect(
      screen.getByText('Use at most 50 characters of plain text, in one line.'),
    ).toBeInTheDocument();
    expect(field('Server')).toHaveFocus();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it.each([
    [422, 'password_required', 'Type the password again.'],
    [500, 'internal_error', 'Unexpected error. Please try again.'],
  ])('explains a refused save (%s %s)', async (status, code, text) => {
    await open();
    server.use(http.put('/api/settings/email', () => apiError(status, code)));

    await press('Save changes');

    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.queryByText('Email settings saved.')).not.toBeInTheDocument();
  });
});

describe('test email', () => {
  it('sends what is on the form, saves nothing, and forgets the result on a change', async () => {
    const sent = await open(SAVED, { email: 'admin@example.com' });

    await type(field('Start of the subject'), '[x]');
    await press('Send test email');

    const text = 'Sent to admin@example.com. Check your inbox.';
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(results().some((region) => region.textContent === text)).toBe(true);
    expect(sent).toEqual({ saved: [], tested: [{ ...BODY, subject_prefix: '[x]' }] });

    await userEvent.type(field('Sender'), 'x');
    expect(screen.queryByText(text)).not.toBeInTheDocument();
  });

  it('needs a server', async () => {
    const sent = await open(emailSettings());

    await press('Send test email');

    expect(await screen.findByText('Enter the server to send a test email.')).toBeInTheDocument();
    expect(field('Server')).toHaveFocus();
    expect(sent.tested).toEqual([]);
  });

  it.each([
    ['connect', undefined, /did not answer/],
    ['tls', undefined, /secure connection failed/],
    ['auth', 535, 'The server refused the user or the password. (Server code: 535)'],
    ['sender_refused', 553, /refused the sender.*553/],
    ['recipient_refused', 550, /refused to send to your address.*550/],
    ['other', 554, /did not accept the email.*554/],
    ['something_new', undefined, 'The server did not accept the email.'],
  ])('explains a failure (%s)', async (reason, code, text) => {
    await open();
    failTest({ code: 'email_test_failed', message: 'x', reason, smtp_code: code });

    await press('Send test email');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(text);
    expect(alert).toHaveFocus(); // the button lost it while the test ran
  });

  it('explains too many tests', async () => {
    await open();
    failTest({ code: 'rate_limited', message: 'x' }, 429);

    await press('Send test email');

    expect(await screen.findByRole('alert')).toHaveTextContent(/Too many attempts/);
  });
});

describe('an admin who signs in with an emailed code', () => {
  const RISK = /Send a test email before saving/;

  it('is warned until these values passed the test', async () => {
    const sent = await open(SAVED, { auth_method: 'otp' });
    expect(screen.queryByText(RISK)).not.toBeInTheDocument();

    await type(field('Sender'), 'me@new.test');
    expect(screen.getByText(RISK)).toBeInTheDocument();
    await press('Send test email');
    await waitFor(() => expect(screen.queryByText(RISK)).not.toBeInTheDocument());

    await userEvent.type(field('Sender'), 'x');
    expect(screen.getByText(RISK)).toBeInTheDocument();
    await press('Save changes'); // a warning, not a wall
    await screen.findByText('Email settings saved.');
    expect(sent.saved).toHaveLength(1);
  });

  it('is told what turning email off means', async () => {
    await open(SAVED, { auth_method: 'otp' });

    await type(field('Server'), '');

    expect(screen.getByText(/Without email you will not receive/)).toBeInTheDocument();
  });

  it('does not worry an admin with a password', async () => {
    await open();

    await type(field('Sender'), 'me@new.test');

    expect(screen.queryByText(RISK)).not.toBeInTheDocument();
  });
});

describe('closing the email dialog', () => {
  const STAYED = /changes you have not saved/;

  it('starts on the server and gives the focus back', async () => {
    await open();
    await waitFor(() => expect(field('Server')).toHaveFocus());

    await userEvent.keyboard('{Escape}'); // nothing was changed

    await closed();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Edit email' })).toHaveFocus());
  });

  it('stays open with changes, says why, and closes with its buttons', async () => {
    const sent = await open();
    await type(field('Sender'), 'me@new.test');

    await userEvent.keyboard('{Escape}');
    expect(await screen.findByText(STAYED)).toBeInTheDocument();
    expect(field('Sender')).toHaveValue('me@new.test');
    const cancel = screen.getByRole('button', { name: 'Cancel' });
    expect(cancel).toHaveFocus(); // so the reason is in view and read out
    expect(cancel).toHaveAccessibleDescription(STAYED);

    await press('Cancel');
    await closed();
    await press('Edit email');
    expect(field('Sender')).toHaveValue(SAVED.sender);
    expect(screen.queryByText(STAYED)).not.toBeInTheDocument();

    await press('Remove the saved password'); // a change too
    await userEvent.keyboard('{Escape}');
    expect(await screen.findByText(STAYED)).toBeInTheDocument();
    await press('Close');
    await closed();
    expect(sent.saved).toEqual([]);
  });

  it('closes with Escape before its form is there', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/settings/email', () => HttpResponse.json(SAVED)),
    );
    // With transitions, as in a browser: the dialog is open a moment before its form is mounted.
    renderWithProviders(<AppRoutes />, { route: '/settings', env: 'default' });
    const pencil = await screen.findByRole('button', { name: 'Edit email' });

    fireEvent.click(pencil);
    expect(screen.queryByRole('form')).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'Escape' });

    await closed();
  });

  it('stays open on a click outside, with changes', async () => {
    await open();
    await type(field('Sender'), 'me@new.test');

    await userEvent.click(document.querySelector('.mantine-Modal-overlay'));

    expect(await screen.findByText(STAYED)).toBeInTheDocument();
    expect(field('Sender')).toHaveValue('me@new.test');
  });
});

describe('email row', () => {
  const show = (settings) => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/settings/email', () => HttpResponse.json(settings)),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });
  };

  it.each([
    [SAVED, 'smtp.mail.test'],
    [emailSettings(), 'Not set up'],
    [
      { ...SAVED, password_unreadable: true },
      'The saved password can no longer be read. Type it again.',
    ],
  ])('says how email is (%#)', async (settings, text) => {
    show(settings);

    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('waits, then says on the page that it cannot be read, with nothing to edit', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/settings/email', async () => {
        await delay(50);
        return apiError(500, 'internal_error');
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    const section = await screen.findByRole('region', { name: 'Services' });
    const row = within(within(section).getByText('Email').closest('li'));
    expect(row.getByLabelText('Loading')).toBeInTheDocument();
    expect(await row.findByRole('alert')).toHaveTextContent(/Unexpected error/);
    expect(screen.queryByRole('button', { name: 'Edit email' })).not.toBeInTheDocument();
  });

  it('is not there for a user, who never asks for it', async () => {
    let asked = false;
    server.use(
      withSession(makeUser()),
      http.get('/api/settings/email', () => {
        asked = true;
        return apiError(403, 'forbidden');
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    await screen.findByRole('region', { name: 'Platform status' });
    expect(screen.queryByRole('region', { name: 'Services' })).not.toBeInTheDocument();
    expect(asked).toBe(false);
  });
});
