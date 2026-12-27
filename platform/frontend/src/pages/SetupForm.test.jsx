import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { apiError, makeUser, server } from '../test/server';

const field = (name) => screen.getByLabelText(name);

// The first administrator enters the email and password of the server's `.env`.
async function reachSetup() {
  server.use(
    http.post('/api/auth/login/start', () => HttpResponse.json({ method: 'password' })),
    http.post('/api/auth/login/verify', () => apiError(403, 'setup_required')),
  );
  renderWithProviders(<AppRoutes />, { route: '/login' });
  await userEvent.type(await screen.findByLabelText(/Email/), 'admin@example.com');
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
  await userEvent.type(await screen.findByLabelText(/Password/), 'the first one');
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
  await screen.findByRole('heading', { name: 'Set up your account' });
}

async function fill() {
  await userEvent.type(field(/First name/), ' Ada ');
  await userEvent.type(field(/Last name/), 'Admin');
  await userEvent.clear(field(/Email/));
  await userEvent.type(field(/Email/), 'ada@example.com');
  await userEvent.type(field(/^New password/), 'one of my own');
  await userEvent.type(field(/^Repeat/), 'one of my own');
}

const save = () => userEvent.click(screen.getByRole('button', { name: 'Save and sign in' }));

describe('SetupForm', () => {
  it('replaces the first password and goes home, without the welcome step', async () => {
    let body;
    await reachSetup();
    server.use(
      http.post('/api/auth/setup', async ({ request }) => {
        body = await request.json();
        const user = makeUser({ first_name: 'Ada', last_name: 'Admin', role: 'admin' });
        return HttpResponse.json({ access_token: 't', user, is_new: false });
      }),
    );
    expect(field(/First name/)).toHaveFocus();
    expect(field(/Email/)).toHaveValue('admin@example.com');

    await fill();
    await save();

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    expect(body).toEqual({
      email: 'admin@example.com',
      password: 'the first one',
      new_email: 'ada@example.com',
      first_name: 'Ada',
      last_name: 'Admin',
      new_password: 'one of my own',
    });
  });

  it('asks for what is missing before calling the server, and goes to it', async () => {
    const setup = vi.fn();
    await reachSetup();
    server.use(http.post('/api/auth/setup', setup));

    await userEvent.type(field(/First name/), 'Ada');
    await userEvent.type(field(/Email/), '@');
    await userEvent.type(field(/^New password/), 'one of my own');
    await userEvent.type(field(/^Repeat/), 'another');
    await save();

    expect(field(/Last name/)).toHaveFocus();
    expect(field(/Last name/)).toBeInvalid();
    expect(field(/Last name/)).toHaveAccessibleDescription('Required');
    expect(field(/Email/)).toHaveAccessibleDescription('Enter a valid email address.');
    expect(field(/^Repeat/)).toHaveAccessibleDescription('The passwords do not match.');
    expect(setup).not.toHaveBeenCalled();
  });

  const badEmail = () =>
    HttpResponse.json(
      {
        error: {
          code: 'validation_error',
          message: 'Invalid request',
          details: [{ loc: ['body', 'new_email'], message: 'not an email' }],
        },
      },
      { status: 422 },
    );

  it.each([
    ['email_taken', () => apiError(409, 'email_taken'), /Email/, /belongs to another account/],
    ['bad email', badEmail, /Email/, /Enter a valid email address/],
    ['same_password', () => apiError(400, 'same_password'), /^New password/, /a different one/],
    ['weak_password', () => apiError(400, 'weak_password'), /^New password/, /too weak/],
  ])('explains %s on its field', async (_, answer, name, message) => {
    await reachSetup();
    server.use(http.post('/api/auth/setup', answer));

    await fill();
    await save();

    await waitFor(() => expect(field(name)).toHaveAccessibleDescription(message));
    expect(field(name)).toHaveFocus();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it.each([
    ['method_off', 403, 'The way this account signs in is turned off.'],
    ['locked', 429, 'Too many failed attempts.'],
    ['rate_limited', 429, 'Too many attempts.'],
    ['validation_error', 422, 'Something went wrong.'],
    ['something_else', 500, 'Something went wrong.'],
  ])('explains a %s answer under the form', async (code, status, message) => {
    await reachSetup();
    server.use(http.post('/api/auth/setup', () => apiError(status, code)));

    await fill();
    await save();

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(field(/^New password/)).toHaveValue('one of my own');
  });

  it('goes back to the email when somebody set the account up meanwhile', async () => {
    await reachSetup();
    server.use(http.post('/api/auth/setup', () => apiError(400, 'invalid_credentials')));

    await fill();
    await save();

    expect(await screen.findByRole('button', { name: 'Continue' })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('The code or password is not correct.');
    expect(field(/Email/)).toHaveValue('admin@example.com');
  });
});
