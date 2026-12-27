import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { accessSettings, apiError, makeUser, server, userPage, withSession } from '../test/server';

const ADMIN = makeUser({
  id: 1,
  email: 'admin@example.com',
  first_name: 'Ada',
  last_name: 'Admin',
  role: 'admin',
});
const USER = makeUser({ id: 3, email: 'ana@example.com', role: 'user' });
const OFF = makeUser({ id: 4, email: 'off@example.com', role: 'user', state: 'deactivated' });
const PASSWORD = makeUser({ id: 5, email: 'pw@example.com', auth_method: 'password' });
const UNFINISHED = makeUser({
  id: 6,
  email: 'half@example.com',
  auth_method: 'password',
  state: 'unfinished',
  is_active: false,
});

function listing(items = [ADMIN, USER, OFF, PASSWORD, UNFINISHED], total = items.length) {
  const requests = [];
  const handler = http.get('/api/users', ({ request }) => {
    const params = new URL(request.url).searchParams;
    // The people waiting are asked for apart (WaitingUsers.test.jsx).
    if (params.get('state') === 'waiting') return HttpResponse.json(userPage());
    requests.push(params);
    return HttpResponse.json({ items, total, page: 1, size: 20 });
  });
  return { handler, requests };
}

async function renderPage(...handlers) {
  server.use(withSession(ADMIN), ...handlers);
  const view = renderWithProviders(<AppRoutes />, { route: '/settings/users' });
  await screen.findByRole('heading', { name: 'Users' });
  return view;
}

const row = (email) => screen.getByRole('row', { name: new RegExp(email) });

// A row's actions live in its "⋯" menu.
async function rowAction(email, item) {
  await userEvent.click(await screen.findByRole('button', { name: `Actions for ${email}` }));
  await userEvent.click(await screen.findByRole('menuitem', { name: item }));
}

describe('UsersPage', () => {
  it('is not found for a user who is not an administrator', async () => {
    server.use(withSession(USER));
    renderWithProviders(<AppRoutes />, { route: '/settings/users' });

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('lists the users with their role, method and state', async () => {
    const { handler, requests } = listing();
    await renderPage(handler);

    expect(await screen.findByText('ana@example.com')).toBeInTheDocument();
    expect(within(row('admin@example.com')).getByText('Administrator')).toBeInTheDocument();
    expect(within(row('ana@example.com')).getByText('Code by email')).toBeInTheDocument();
    expect(within(row('ana@example.com')).queryByText('Active')).not.toBeInTheDocument();
    expect(within(row('pw@example.com')).getByText('Password')).toBeInTheDocument();
    expect(within(row('half@example.com')).getByText('Not finished')).toBeInTheDocument();
    expect(within(row('off@example.com')).getByText('Deactivated')).toBeInTheDocument();
    expect(requests[0].getAll('state')).toEqual(['active', 'unfinished', 'deactivated']);
  });

  it('offers what can be done with each account', async () => {
    const sso = makeUser({ id: 9, email: 'nas@example.com', auth_method: 'sso' });
    const { handler } = listing([ADMIN, USER, OFF, PASSWORD, UNFINISHED, sso]);
    await renderPage(handler);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Actions for admin@example.com' }),
    );
    const own = await screen.findAllByRole('menuitem');
    expect(own.map((item) => item.textContent)).toEqual(['Edit user']);
    await userEvent.keyboard('{Escape}');

    const link = 'Send link to choose a password';
    for (const [email, actions] of [
      ['nas@example.com', ['Edit user', 'Delete user']],
      ['ana@example.com', ['Edit user', 'Delete user']],
      ['off@example.com', ['Edit user', 'Delete user']],
      ['pw@example.com', ['Edit user', link, 'Delete user']],
      ['half@example.com', ['Edit user', link, 'Delete user']],
    ]) {
      await userEvent.click(screen.getByRole('button', { name: `Actions for ${email}` }));
      await screen.findByRole('menuitem', { name: 'Delete user' });
      const items = screen.getAllByRole('menuitem');
      expect(items.map((item) => item.textContent)).toEqual(actions);
      await userEvent.keyboard('{Escape}');
      await waitFor(() => expect(screen.queryByRole('menuitem')).not.toBeInTheDocument());
    }
  });

  it('searches and filters, back to the first page', async () => {
    const { handler, requests } = listing();
    await renderPage(handler);

    await userEvent.type(screen.getByRole('textbox', { name: 'Search' }), 'ana');
    await waitFor(() => expect(requests.at(-1).get('q')).toBe('ana'), { timeout: 2000 });
    await userEvent.click(screen.getByRole('button', { name: 'Filters' }));
    await userEvent.click(await screen.findByRole('combobox', { name: 'Role' }));
    await userEvent.click(await screen.findByRole('option', { name: 'Administrator' }));
    await waitFor(() => expect(requests.at(-1).get('role')).toBe('admin'));
    await userEvent.click(screen.getByRole('combobox', { name: 'Status' }));
    await userEvent.click(await screen.findByRole('option', { name: 'Deactivated' }));

    await waitFor(() => expect(requests.at(-1).getAll('state')).toEqual(['deactivated']));
    expect(requests.at(-1).get('page')).toBe('1');
    expect(screen.getByRole('button', { name: 'Filters (2)' })).toBeInTheDocument();
  });

  it('says when no user matches', async () => {
    const { handler } = listing([]);
    await renderPage(handler);

    expect(await screen.findByText('No users match these filters.')).toBeInTheDocument();
  });

  it('pages through long lists', async () => {
    const { handler, requests } = listing([USER], 45);
    await renderPage(handler);

    await userEvent.click(await screen.findByRole('button', { name: 'Next page' }));

    await waitFor(() => expect(requests.at(-1).get('page')).toBe('2'));
  });

  it('creates a code user', async () => {
    let body;
    const { handler } = listing();
    await renderPage(
      handler,
      http.post('/api/users', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(makeUser({ id: 9, ...body }), { status: 201 });
      }),
    );

    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });
    await userEvent.type(await within(dialog).findByLabelText(/Email/), 'luis@example.com');
    await userEvent.type(within(dialog).getByLabelText('First name'), 'Luis');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create user' }));

    await waitFor(() =>
      expect(body).toEqual({
        email: 'luis@example.com',
        first_name: 'Luis',
        last_name: '',
        role: 'user',
        auth_method: 'otp',
        language: 'en',
      }),
    );
    expect(await screen.findByText('User created.')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('checks the email before creating', async () => {
    const create = vi.fn();
    const { handler } = listing();
    await renderPage(handler, http.post('/api/users', create));

    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });
    await userEvent.type(await within(dialog).findByLabelText(/Email/), 'luis@example');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create user' }));

    expect(await within(dialog).findByText('Enter a valid email address.')).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it.each([
    ['email_taken', 409, 'There is already a user with this email.'],
    ['method_off', 409, 'This way to sign in is turned off.'],
    ['no_site_url', 409, 'The server does not know its own address'],
    ['email_not_configured', 503, 'Email is not set up.'],
    ['validation_error', 422, 'Check the fields'],
    ['something', 500, 'Something went wrong.'],
  ])('explains a %s answer when creating', async (code, status, message) => {
    const { handler } = listing();
    await renderPage(
      handler,
      http.post('/api/users', () => apiError(status, code)),
    );

    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });
    await userEvent.type(await within(dialog).findByLabelText(/Email/), 'luis@example.com');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create user' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(message);
  });

  it('shows the last-admin guard and closes with Cancel', async () => {
    const { handler } = listing();
    await renderPage(
      handler,
      http.patch('/api/users/1', () => apiError(409, 'last_admin')),
    );

    await rowAction('admin@example.com', 'Edit user');
    const dialog = await screen.findByRole('dialog', { name: 'Edit user' });
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Save changes' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'At least one administrator able to sign in must remain.',
    );

    expect(within(dialog).getByRole('alert')).toHaveFocus();

    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Actions for admin@example.com' })).toHaveFocus(),
    );
  });

  it('names the close button and returns focus to "New user" when the row is gone', async () => {
    const { handler } = listing();
    await renderPage(
      handler,
      http.delete('/api/users/3', () => new HttpResponse(null, { status: 204 })),
    );
    await rowAction('ana@example.com', 'Delete user');
    const dialog = await screen.findByRole('dialog', { name: 'Delete user' });
    expect(within(dialog).getByRole('button', { name: 'Close' })).toBeInTheDocument();

    server.use(listing([ADMIN]).handler);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));

    await waitFor(() =>
      expect(
        screen.queryByRole('button', { name: 'Actions for ana@example.com' }),
      ).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: 'New user' })).toHaveFocus());
  });

  it('deletes a user after confirming', async () => {
    const remove = vi.fn(() => new HttpResponse(null, { status: 204 }));
    const { handler } = listing();
    await renderPage(handler, http.delete('/api/users/3', remove));

    await rowAction('ana@example.com', 'Delete user');
    const dialog = await screen.findByRole('dialog', { name: 'Delete user' });
    expect(
      within(dialog).getByText('Delete ana@example.com? This cannot be undone.'),
    ).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));

    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    expect(await screen.findByText('ana@example.com has been deleted.')).toBeInTheDocument();
  });

  it('explains a failed delete', async () => {
    const { handler } = listing();
    await renderPage(
      handler,
      http.delete('/api/users/3', () => apiError(409, 'cannot_delete_self')),
    );

    await rowAction('ana@example.com', 'Delete user');
    const dialog = await screen.findByRole('dialog', { name: 'Delete user' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'You cannot delete your own account.',
    );
  });

  async function newUser() {
    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });
    await userEvent.type(await within(dialog).findByLabelText(/Email/), 'pw@example.com');
    return dialog;
  }
  async function pickMethod(dialog, name) {
    await userEvent.click(await within(dialog).findByRole('combobox', { name: 'Sign-in method' }));
    await userEvent.click(await screen.findByRole('option', { name }));
  }

  it.each([
    [true, 'Saved. pw@example.com will get a link to choose a password.'],
    [false, /^Saved, but the email to pw@example.com could not be sent. Send the link again/],
  ])('creates a password user, whose link was sent: %s', async (sent, message) => {
    let body;
    await renderPage(
      listing().handler,
      http.post('/api/users', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...UNFINISHED, ...body, link_sent: sent }, { status: 201 });
      }),
    );

    const dialog = await newUser();
    expect(within(dialog).getByText(/^They get a code by email/)).toBeInTheDocument();
    await pickMethod(dialog, 'Password');
    expect(within(dialog).getByText(/^They get a link by email to choose it/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText(/password/i)).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create user' }));

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(body).toMatchObject({ email: 'pw@example.com', auth_method: 'password' });
    expect(body).not.toHaveProperty('password');
  });

  it('only offers the ways to sign in that are on', async () => {
    await renderPage(
      listing().handler,
      http.get('/api/settings/access', () => HttpResponse.json(accessSettings({ otp: 'off' }))),
    );

    const dialog = await newUser();
    const method = within(dialog).getByRole('combobox', { name: 'Sign-in method' });
    expect(method).toHaveValue('Password');
    await userEvent.click(method);
    expect(screen.getAllByRole('option').map((option) => option.textContent)).toEqual(['Password']);
    await userEvent.keyboard('{Escape}');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));

    // The one an account already has stays in its form.
    await rowAction('ana@example.com', 'Edit user');
    const edit = await screen.findByRole('dialog', { name: 'Edit user' });
    expect(await within(edit).findByRole('combobox', { name: 'Sign-in method' })).toHaveValue(
      'Code by email',
    );
  });

  it('does not create accounts when only SSO is on', async () => {
    await renderPage(
      listing().handler,
      http.get('/api/settings/access', () =>
        HttpResponse.json(accessSettings({ sso: 'signup', otp: 'off', password: 'off' }, {}, true)),
      ),
    );

    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });

    expect(await within(dialog).findByText(/^Code by email and password are off/)).toBeVisible();
    expect(within(dialog).queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: 'Create user' })).not.toBeInTheDocument();
  });

  it('shows whom an SSO account signs in as, and does not let its method change', async () => {
    const sso = makeUser({
      id: 9,
      email: 'nas@example.com',
      auth_method: 'sso',
      external_username: 'ana.nas',
    });
    let body;
    await renderPage(
      listing([ADMIN, sso]).handler,
      http.get('/api/settings/access', () =>
        HttpResponse.json(accessSettings({ sso: 'signup' }, {}, true)),
      ),
      http.patch('/api/users/9', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...sso, ...body, link_sent: null });
      }),
    );
    expect(await screen.findByText('SSO, as ana.nas')).toBeInTheDocument();

    await rowAction('nas@example.com', 'Edit user');
    const dialog = await screen.findByRole('dialog', { name: 'Edit user' });
    const email = await within(dialog).findByLabelText(/Email/);

    expect(screen.queryByRole('menuitem', { name: /Send link/ })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('combobox', { name: 'Sign-in method' })).toBeNull();
    expect(within(dialog).getByText('SSO, as ana.nas')).toBeInTheDocument();
    expect(email).toHaveAccessibleDescription(/the one of their account in the provider/);
    await userEvent.clear(email);
    await userEvent.type(email, 'new@example.com');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(body).toEqual({ email: 'new@example.com' }));
    expect(await screen.findByText('Changes saved.')).toBeInTheDocument();
  });

  it('says why the form cannot open', async () => {
    let answer;
    const access = new Promise((resolve) => (answer = resolve));
    await renderPage(
      listing().handler,
      http.get('/api/settings/access', () => access),
    );

    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });
    expect(within(dialog).getByLabelText('Loading')).toBeInTheDocument();
    answer(apiError(403, 'forbidden'));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'You no longer have permission for this.',
    );
  });

  it('sends only what changed of a user', async () => {
    const bodies = [];
    await renderPage(
      listing().handler,
      http.patch('/api/users/3', async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json({ ...USER, link_sent: null });
      }),
    );
    const edit = async () => {
      await rowAction('ana@example.com', 'Edit user');
      const dialog = await screen.findByRole('dialog', { name: 'Edit user' });
      await within(dialog).findByLabelText(/Email/);
      return dialog;
    };

    let dialog = await edit();
    await userEvent.click(within(dialog).getByRole('switch', { name: 'Access to the platform' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText('Changes saved.')).toBeInTheDocument();

    dialog = await edit();
    const email = within(dialog).getByLabelText(/Email/);
    await userEvent.clear(email);
    await userEvent.type(email, ' other@example.com ');
    await userEvent.type(within(dialog).getByLabelText('Last name'), ' ');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }));

    await waitFor(() =>
      expect(bodies).toEqual([{ is_active: false }, { email: 'other@example.com' }]),
    );
  });

  it('warns what changing the method does, both ways', async () => {
    let body;
    await renderPage(
      listing().handler,
      http.patch('/api/users/3', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...USER, ...body, state: 'unfinished', link_sent: true });
      }),
    );

    await rowAction('ana@example.com', 'Edit user');
    const dialog = await screen.findByRole('dialog', { name: 'Edit user' });
    await within(dialog).findByLabelText(/Email/);
    expect(within(dialog).queryByText(/closes their open sessions/)).not.toBeInTheDocument();
    await pickMethod(dialog, 'Password');
    expect(
      within(dialog).getByText(
        'Changing it closes their open sessions. They get a link by email to choose it. ' +
          'Nobody else knows it. Until they do, they cannot sign in.',
      ),
    ).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }));

    expect(
      await screen.findByText('Saved. ana@example.com will get a link to choose a password.'),
    ).toBeInTheDocument();
    expect(body).toEqual({ auth_method: 'password' });
  });

  it('shows an unfinished account as one with access, and a deactivated one without', async () => {
    await renderPage(listing().handler);
    for (const [email, access] of [
      ['half@example.com', true],
      ['off@example.com', false],
    ]) {
      await rowAction(email, 'Edit user');
      const dialog = await screen.findByRole('dialog', { name: 'Edit user' });
      const input = await within(dialog).findByRole('switch', { name: 'Access to the platform' });
      expect(input.checked).toBe(access);
      expect(input).toHaveAccessibleDescription(/^Turning it off signs them out everywhere/);
      await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    }
  });

  it('promises no link to an account without access until it is given back', async () => {
    await renderPage(listing().handler);
    await rowAction('off@example.com', 'Edit user');
    const dialog = await screen.findByRole('dialog', { name: 'Edit user' });

    await pickMethod(dialog, 'Password');
    expect(within(dialog).getByText('Changing it closes their open sessions.')).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole('switch', { name: 'Access to the platform' }));
    expect(within(dialog).getByText(/They get a link by email to choose it/)).toBeInTheDocument();
  });

  it('sends the link again, and gives the focus back to the menu', async () => {
    const send = vi.fn(() => new HttpResponse(null, { status: 204 }));
    await renderPage(listing().handler, http.post('/api/users/6/send-link', send));

    await rowAction('half@example.com', 'Send link to choose a password');

    expect(await screen.findByText('Link sent to half@example.com.')).toBeInTheDocument();
    expect(send).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Actions for half@example.com' })).toHaveFocus(),
    );
  });

  it.each([
    ['no_link', 409, 'This account does not use a password, or has no access.'],
    ['method_off', 409, /^This way to sign in is turned off/],
    ['email_failed', 503, /^The email could not be sent/],
    ['rate_limited', 429, /^Too many attempts/],
    ['user_not_found', 404, 'This user no longer exists.'],
  ])('explains a %s answer when sending the link', async (code, status, message) => {
    await renderPage(
      listing().handler,
      http.post('/api/users/5/send-link', () => apiError(status, code)),
    );

    await rowAction('pw@example.com', 'Send link to choose a password');

    expect(await screen.findByText(message)).toBeInTheDocument();
  });
});
