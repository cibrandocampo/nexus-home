import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { StrictMode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { apiError, authConfig, makeUser, server, withSession } from '../test/server';

const NAS = 'Synology';
const SESSION = { access_token: 't', user: makeUser({ auth_method: 'sso' }), is_new: false };

const withConfig = (overrides) =>
  http.get('/api/auth/config', () =>
    HttpResponse.json(authConfig({ sso_name: NAS, ...overrides })),
  );
const open = (route = '/login', config = {}) => {
  server.use(withConfig(config));
  return renderWithProviders(
    // As in main.jsx: every effect runs twice.
    <StrictMode>
      <AppRoutes />
    </StrictMode>,
    { route },
  );
};
const button = () => screen.findByRole('link', { name: `Sign in with ${NAS}` });
// The router moves in a transition, a moment after the page shows the result.
const clean = (router) =>
  waitFor(() => expect(router.location).toMatchObject({ pathname: '/login', search: '' }));
const overview = () => screen.findByRole('heading', { name: 'Overview' });
const press = async (name) => userEvent.click(await screen.findByRole('button', { name }));

afterEach(() => {
  vi.useRealTimers();
});

describe('the button of the identity provider', () => {
  it('is a page load, before the email form', async () => {
    open();

    const sso = await button();
    expect(sso).toHaveAttribute('href', '/api/auth/oidc/start');
    const email = screen.getByLabelText(/Email/);
    expect(sso.compareDocumentPosition(email)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(screen.getByText('or')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('is alone when it is the only way in', async () => {
    open('/login', { email_form: false });

    expect(await button()).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Email/)).not.toBeInTheDocument();
    expect(screen.queryByText('or')).not.toBeInTheDocument();
    expect(screen.queryByText(/^There is no way to sign in/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Continue' })).not.toBeInTheDocument();
  });

  it('is not there without a provider', async () => {
    open('/login', { sso_name: null });

    expect(await screen.findByLabelText(/Email/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^Sign in with/ })).not.toBeInTheDocument();
    expect(screen.queryByText('or')).not.toBeInTheDocument();
  });

  it('is what an account that uses it is sent to, until the person goes on', async () => {
    server.use(http.post('/api/auth/login/start', () => HttpResponse.json({ method: 'sso' })));
    open();

    await userEvent.type(await screen.findByLabelText(/Email/), 'ana@example.com');
    await press('Continue');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'That account signs in with Synology: use its button.',
    );
    expect(await button()).toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText(/Email/));
    await userEvent.type(screen.getByLabelText(/Email/), 'ana@example');
    await press('Continue');
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter a valid email address.');
  });
});

describe('back from the identity provider', () => {
  it.each([
    ['unavailable', 'Synology is not available right now.'],
    ['denied', 'That Synology account cannot use this platform.'],
    ['no_email', 'Your Synology account has no valid email address.'],
    ['no_account', 'There is no account here for that Synology account.'],
    ['email_taken', 'belongs to an account that signs in another way.'],
    ['email_changed', 'The email of your Synology account has changed.'],
    ['off', 'Signing in with Synology is turned off.'],
    ['limited', 'Too many attempts.'],
    ['failed', 'We could not sign you in with Synology.'],
    ['done', 'We could not sign you in with Synology.'], // but there is no session
    ['constructor', 'We could not sign you in with Synology.'],
    ['<b>x</b>', 'We could not sign you in with Synology.'],
  ])('explains %s once, and cleans the address', async (result, message) => {
    const { router } = open(`/login?sso=${encodeURIComponent(result)}`);

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    await clean(router);
    expect(router.type).toBe('REPLACE'); // going back does not tell it again
    expect(await button()).toBeInTheDocument();
    expect(screen.getByLabelText(/Email/)).toBeInTheDocument();
  });

  it('names nobody when the server no longer has a provider', async () => {
    open('/login?sso=off', { sso_name: null });

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Signing in with SSO is turned off.',
    );
  });

  it('forgets the message when the person goes on with the email', async () => {
    server.use(http.post('/api/auth/login/start', () => HttpResponse.json({ method: 'password' })));
    open('/login?sso=denied');
    await screen.findByRole('alert');

    await userEvent.type(screen.getByLabelText(/Email/), 'ana@example.com');
    await press('Continue');

    expect(await screen.findByLabelText(/Password/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await press('Use another email');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('gives way to what is wrong with the email', async () => {
    server.use(http.post('/api/auth/login/start', () => apiError(404, 'user_not_found')));
    open('/login?sso=denied');
    await screen.findByRole('alert');

    await userEvent.type(screen.getByLabelText(/Email/), 'ana@example.com');
    await press('Continue');

    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent('There is no account with this email.'),
    );
  });

  it('done: opens the app with the session it brings', async () => {
    server.use(withSession(SESSION.user));
    const { router } = open('/login?sso=done');

    expect(await overview()).toBeInTheDocument();
    expect(router.location).toMatchObject({ pathname: '/', search: '' });
  });

  it('pending: has to wait for an administrator', async () => {
    const { router } = open('/login?sso=pending');

    expect(await screen.findByRole('heading', { name: 'Waiting for approval' })).toHaveFocus();
    await clean(router);
    await press('Back');
    expect(await button()).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('linking an account that exists', () => {
  // The server's side: which account it is, and what it says to the proof. Returns what was asked.
  function linking(method, answer = () => HttpResponse.json(SESSION)) {
    const asked = { starts: 0, proofs: [] };
    server.use(
      http.post('/api/auth/oidc/link/start', () => {
        asked.starts += 1;
        return HttpResponse.json({ email: 'ana@example.com', method });
      }),
      http.post('/api/auth/oidc/link', async ({ request }) => {
        asked.proofs.push(await request.json());
        return answer();
      }),
    );
    return asked;
  }
  const title = () => screen.findByRole('heading', { name: 'You already have an account' });
  async function typeCode() {
    await userEvent.click(await screen.findByRole('textbox', { name: 'Code digit 1 of 6' }));
    await userEvent.keyboard('123456');
  }
  const typePassword = async () =>
    userEvent.type(await screen.findByLabelText(/Password/), 'correct horse battery');

  it('with its password', async () => {
    const asked = linking('password');
    const { router, container } = open('/login?sso=link');

    expect(await title()).toBeInTheDocument();
    await clean(router);
    expect(screen.getByText(/Enter its password to link it to Synology/)).toHaveTextContent(
      'There is an account with the email ana@example.com.',
    );
    await waitFor(() => expect(screen.getByLabelText(/Password/)).toHaveFocus());
    expect(container.querySelector('input[autocomplete="username"]')).toHaveValue(
      'ana@example.com',
    );
    await typePassword();
    await press('Link and sign in');

    expect(await overview()).toBeInTheDocument();
    expect(asked).toEqual({ starts: 1, proofs: [{ password: 'correct horse battery' }] });
  });

  it('with a code, sent once', async () => {
    const asked = linking('otp');
    open('/login?sso=link');

    expect(await title()).toBeInTheDocument();
    expect(screen.getByText(/Enter the code we have just sent there/)).toBeInTheDocument();
    await typeCode();
    await press('Link and sign in');

    expect(await overview()).toBeInTheDocument();
    expect(asked).toEqual({ starts: 1, proofs: [{ code: '123456' }] });
  });

  it('says what is going on while the server answers', async () => {
    server.use(http.post('/api/auth/oidc/link/start', () => new Promise(() => {})));
    open('/login?sso=link');

    expect(await screen.findByRole('status')).toHaveTextContent('Signing you in…');
    expect(screen.queryByLabelText(/Email/)).not.toBeInTheDocument();
  });

  it('sends another code for the same account', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asked = linking('otp');
    open('/login?sso=link');
    await title();
    for (let second = 0; second < 30; second += 1) {
      await act(() => vi.advanceTimersByTimeAsync(1000));
    }

    await press('Send a new code');

    expect(await screen.findByText('New code in 30 s')).toBeInTheDocument();
    expect(asked.starts).toBe(2);
  });

  it.each([
    [400, 'expired', 'Linking the account took too long.'],
    [403, 'method_off', 'Signing in with Synology is turned off.'],
    [429, 'rate_limited', 'Too many attempts.'],
    [503, 'email_not_configured', 'Email is not set up on this platform.'],
    [500, 'internal_error', 'We could not sign you in with Synology.'],
  ])('goes back to the button when it cannot start: %s %s', async (status, code, message) => {
    server.use(http.post('/api/auth/oidc/link/start', () => apiError(status, code)));
    open('/login?sso=link');

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(await button()).toBeInTheDocument();
    expect(screen.getByLabelText(/Email/)).toHaveValue('');
  });

  it.each([
    ['password', 'expired', 400, 'Linking the account took too long.'],
    ['password', 'method_off', 403, 'Signing in with Synology is turned off.'],
    ['otp', 'expired', 400, 'Linking the account took too long.'],
    ['otp', 'method_off', 403, 'Signing in with Synology is turned off.'],
  ])('ends, back at the button: %s, %s', async (method, code, status, message) => {
    linking(method, () => apiError(status, code));
    open('/login?sso=link');
    await title();

    await (method === 'otp' ? typeCode() : typePassword());
    await press('Link and sign in');

    expect(await button()).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(message);
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it.each([
    ['password', 'invalid_credentials', 400, 'The code or password is not correct.'],
    ['otp', 'invalid_credentials', 400, 'The code or password is not correct.'],
    ['password', 'locked', 429, 'Too many failed attempts.'],
    ['otp', 'rate_limited', 429, 'Too many attempts.'],
  ])('stays to try again: %s, %s', async (method, code, status, message) => {
    linking(method, () => apiError(status, code));
    open('/login?sso=link');
    await title();

    await (method === 'otp' ? typeCode() : typePassword());
    await press('Link and sign in');

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(await title()).toBeInTheDocument();
  });

  it('going back leaves an ordinary sign-in', async () => {
    let body;
    linking('password');
    server.use(
      http.post('/api/auth/login/start', () => HttpResponse.json({ method: 'password' })),
      http.post('/api/auth/login/verify', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(SESSION);
      }),
    );
    open('/login?sso=link');
    await title();

    await press('Back');
    expect(await button()).toBeInTheDocument();
    await press('Continue');
    await typePassword();
    await press('Sign in');

    expect(await overview()).toBeInTheDocument();
    expect(body).toEqual({ email: 'ana@example.com', password: 'correct horse battery' });
  });
});
