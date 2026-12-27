import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router';
import { describe, expect, it } from 'vitest';

import { api } from '../api/client';
import { suspect } from '../api/connection';
import { AppRoutes } from '../App';
import i18n from '../i18n';
import { renderWithProviders } from '../test/render';
import { apiError, makeUser, server, unauthorized, withSession } from '../test/server';
import { ever } from '../test/watch';
import { AuthProvider } from './AuthContext';
import { RequireRole, RequireSession } from './routes';

describe('session', () => {
  it('shows a loader while the session is restored', () => {
    server.use(http.post('/api/auth/refresh', () => new Promise(() => {})));
    renderWithProviders(<AppRoutes />);

    expect(screen.getByLabelText('Loading')).toBeInTheDocument();
  });

  it("applies the user's saved language and colour scheme", async () => {
    server.use(withSession(makeUser({ language: 'gl', theme: 'dark' })));
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Resumo' })).toBeInTheDocument();
    expect(i18n.resolvedLanguage).toBe('gl');
    expect(document.documentElement).toHaveAttribute('data-mantine-color-scheme', 'dark');
  });

  it('sends a user without a name to the welcome step', async () => {
    server.use(withSession(makeUser({ first_name: '', last_name: '' })));
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Welcome!' })).toBeInTheDocument();
  });

  it('answers not found when the role is not enough', async () => {
    server.use(withSession());
    renderWithProviders(
      <AuthProvider>
        <Routes>
          <Route element={<RequireSession />}>
            <Route element={<RequireRole min="admin" />}>
              <Route path="/" element={<p>admin area</p>} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>,
    );

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('goes back to the login page when the server ends the session', async () => {
    server.use(withSession(), http.get('/api/things', unauthorized));
    renderWithProviders(<AppRoutes />);
    await screen.findByRole('heading', { name: 'Overview' });
    server.use(http.post('/api/auth/refresh', unauthorized));

    await act(() => api('/things').catch(() => {}));

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('comes back to the page it was on once signed in again', async () => {
    server.use(
      withSession(),
      http.get('/api/things', unauthorized),
      http.post('/api/auth/login/start', () => HttpResponse.json({ method: 'password' })),
      http.post('/api/auth/login/verify', () =>
        HttpResponse.json({ access_token: 't2', user: makeUser(), is_new: false }),
      ),
    );
    renderWithProviders(<AppRoutes />, { route: '/profile' });
    await screen.findByRole('heading', { name: 'Profile' });
    server.use(http.post('/api/auth/refresh', unauthorized));
    await act(() => api('/things').catch(() => {}));

    await userEvent.type(await screen.findByLabelText(/Email/), 'ana@example.com');
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await userEvent.type(await screen.findByLabelText(/^Password/), 'a-long-password');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('heading', { name: 'Profile' })).toBeInTheDocument();
  });

  it('logs out locally even when the server cannot be reached', async () => {
    server.use(
      withSession(),
      http.post('/api/auth/logout', () => HttpResponse.error()),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Log out' }));

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('takes whoever signs in after a log out home, not to the page of the previous person', async () => {
    server.use(
      withSession(),
      http.post('/api/auth/logout', () => new HttpResponse(null, { status: 204 })),
      http.post('/api/auth/login/start', () => HttpResponse.json({ method: 'password' })),
      http.post('/api/auth/login/verify', () =>
        HttpResponse.json({ access_token: 't2', user: makeUser({ id: 9 }), is_new: false }),
      ),
    );
    renderWithProviders(<AppRoutes />, { route: '/profile' });
    await userEvent.click(await screen.findByRole('button', { name: 'Log out' }));

    await userEvent.type(await screen.findByLabelText(/Email/), 'other@example.com');
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    await userEvent.type(await screen.findByLabelText(/^Password/), 'a-long-password');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
  });
});

// Once signed in, the menus are only on the screens before the app: the welcome step of a new account.
const newUser = (overrides) => makeUser({ first_name: '', last_name: '', ...overrides });

describe('preferences menus', () => {
  it('tells the user when a colour scheme could not be saved', async () => {
    server.use(
      withSession(newUser()),
      http.patch('/api/auth/me', () => apiError(500, 'boom')),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Colour scheme' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Dark' }));

    expect(await screen.findByText('Unexpected error. Please try again.')).toBeInTheDocument();
  });

  it('tells the user when a preference could not be saved', async () => {
    server.use(
      withSession(newUser()),
      http.patch('/api/auth/me', () => apiError(500, 'boom')),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Language' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Español' }));

    expect(await screen.findByText('Error inesperado. Inténtalo de nuevo.')).toBeInTheDocument();
  });

  it('changes the colour scheme for a visitor without saving it anywhere', async () => {
    renderWithProviders(<AppRoutes />, { route: '/login' });

    await userEvent.click(await screen.findByRole('button', { name: 'Colour scheme' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Dark' }));

    // An unexpected PATCH /api/auth/me would fail the test (MSW rejects unhandled requests).
    expect(document.documentElement).toHaveAttribute('data-mantine-color-scheme', 'dark');
  });

  it('saves the system colour scheme as "system"', async () => {
    let saved;
    server.use(
      withSession(newUser({ theme: 'dark' })),
      http.patch('/api/auth/me', async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json(newUser({ theme: saved.theme }));
      }),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Colour scheme' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'System' }));

    await waitFor(() => expect(saved).toEqual({ theme: 'system' }));
  });

  it('keeps the chosen colour scheme and language while they are being saved', async () => {
    server.use(
      withSession(newUser()),
      http.patch('/api/auth/me', () => new Promise(() => {})),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Colour scheme' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Dark' }));
    await userEvent.click(screen.getByRole('button', { name: 'Language' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Galego' }));

    expect(await screen.findByRole('heading', { name: 'Dámosche a benvida!' })).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute('data-mantine-color-scheme', 'dark');
  });

  it('changes the language for a visitor without saving it anywhere', async () => {
    renderWithProviders(<AppRoutes />, { route: '/login' });

    await userEvent.click(await screen.findByRole('button', { name: 'Language' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Español' }));

    expect(await screen.findByRole('heading', { name: 'Entrar' })).toBeInTheDocument();
  });

  it("saves the language in a logged-in user's profile", async () => {
    let saved;
    server.use(
      withSession(newUser()),
      http.patch('/api/auth/me', async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json(newUser({ language: saved.language }));
      }),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Language' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Galego' }));

    await waitFor(() => expect(saved).toEqual({ language: 'gl' }));
    expect(await screen.findByRole('heading', { name: 'Dámosche a benvida!' })).toBeInTheDocument();
  });
});

describe('session, when the platform cannot be reached on load', () => {
  const layer = () => screen.queryByRole('dialog', { name: 'No connection to nexusHome' });
  const healthy = () => HttpResponse.json({ status: 'ok' });

  // The refresh answers in turn (the last one repeats); counts the calls.
  function refreshAnswers(...answers) {
    const calls = { refresh: 0 };
    server.use(
      http.post('/api/auth/refresh', () => {
        const answer = answers[Math.min(calls.refresh, answers.length - 1)];
        calls.refresh += 1;
        return answer();
      }),
    );
    return calls;
  }

  it('shows the layer, never the sign-in page, and signs in once the platform is back', async () => {
    let platformUp = false;
    server.use(http.get('/api/health', () => (platformUp ? healthy() : HttpResponse.error())));
    const calls = refreshAnswers(() =>
      platformUp
        ? HttpResponse.json({ access_token: 't', user: makeUser() })
        : HttpResponse.error(),
    );
    const signIn = ever.text('Sign in');
    renderWithProviders(<AppRoutes />);

    await waitFor(() => expect(layer()).toHaveAttribute('open'));
    expect(screen.getByLabelText('Loading', { selector: '*' })).toBeInTheDocument();
    platformUp = true;
    await act(() => suspect());

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    expect(layer()).toBeNull();
    expect(signIn.stop()).toBe(false);
    expect(calls.refresh).toBe(2);
  });

  it.each([
    ['a JSON 500', () => apiError(500, 'internal_error')],
    ['a 503 database_unavailable', () => apiError(503, 'database_unavailable')],
  ])('waits under the layer after %s while health answers 503', async (_name, answer) => {
    server.use(http.get('/api/health', () => apiError(503, 'database_unavailable')));
    refreshAnswers(answer);
    const signIn = ever.text('Sign in');
    renderWithProviders(<AppRoutes />);

    await waitFor(() => expect(layer()).toHaveAttribute('open'));
    expect(screen.getByLabelText('Loading', { selector: '*' })).toBeInTheDocument();
    expect(signIn.stop()).toBe(false);
  });

  it.each([
    ['a JSON 500', () => apiError(500, 'internal_error')],
    ['a 503 database_unavailable', () => apiError(503, 'database_unavailable')],
  ])('goes to the sign-in page after %s when health answers 200', async (_name, answer) => {
    const calls = refreshAnswers(answer);
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(calls.refresh).toBe(1);
  });

  it.each([
    ['401', unauthorized],
    ['429', () => apiError(429, 'rate_limited')],
  ])(
    'goes to the sign-in page at once after a %s, without asking health',
    async (_name, answer) => {
      let asked = 0;
      server.use(
        http.get('/api/health', () => {
          asked += 1;
          return healthy();
        }),
      );
      refreshAnswers(answer);
      renderWithProviders(<AppRoutes />);

      expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
      expect(asked).toBe(0);
    },
  );

  it('tries once more after a one-off drop, then signs in', async () => {
    const calls = refreshAnswers(
      () => HttpResponse.error(),
      () => HttpResponse.json({ access_token: 't', user: makeUser() }),
    );
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    expect(calls.refresh).toBe(2);
    expect(layer()).toBeNull();
  });

  it('does not loop when the refresh keeps failing at the proxy while health answers 200', async () => {
    const calls = refreshAnswers(
      () => new HttpResponse('<h1>502 Bad Gateway</h1>', { status: 502 }),
    );
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    await act(() => new Promise((resolve) => setTimeout(resolve, 300)));
    expect(calls.refresh).toBe(2); // the first try and one more, no loop
  });
});
