import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { useNavigate } from 'react-router';
import { describe, expect, it } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { apiError, makeUser, server, unauthorized, withSession } from '../test/server';

const LINK = '/activate#a-token.signed';

async function choose(password = 'one of my own', again = password) {
  await userEvent.type(await screen.findByLabelText(/^New password/), password);
  await userEvent.type(screen.getByLabelText(/^Repeat/), again);
  await userEvent.click(screen.getByRole('button', { name: 'Save and sign in' }));
}

// Answers the link, keeping what was sent.
function accepts(user = makeUser()) {
  const sent = [];
  server.use(
    http.post('/api/auth/password-link', async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json({ access_token: 'new', user, is_new: false });
    }),
  );
  return sent;
}

const uselessLink = () => screen.findByRole('heading', { name: 'This link no longer works' });

describe('ActivatePage', () => {
  it('takes the token out of the address, saves the password and signs in', async () => {
    const sent = accepts();
    const { router } = renderWithProviders(<AppRoutes />, { route: LINK });

    const password = await screen.findByLabelText(/^New password/);
    await waitFor(() => expect(router.location.hash).toBe(''));
    expect(router.location).toMatchObject({ pathname: '/activate', state: null });
    expect(password).toHaveFocus();
    await choose();

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    expect(sent).toEqual([{ token: 'a-token.signed', password: 'one of my own' }]);
  });

  it('asks a person without a name for it afterwards', async () => {
    accepts(makeUser({ first_name: '', last_name: '' }));
    renderWithProviders(<AppRoutes />, { route: LINK });

    await choose();

    expect(await screen.findByRole('heading', { name: 'Welcome!' })).toBeInTheDocument();
  });

  it('replaces whoever was signed in, and forgets their data', async () => {
    server.use(withSession(makeUser({ email: 'other@example.com' })));
    accepts(makeUser({ id: 2, email: 'ana@example.com' }));
    const { queryClient } = renderWithProviders(<AppRoutes />, { route: LINK });
    queryClient.setQueryData(['theirs'], 'private');

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Save and sign in' })).toBeEnabled(),
    );
    await choose();
    await screen.findByRole('heading', { name: 'Overview' });
    await userEvent.click(screen.getByRole('link', { name: 'Profile' }));

    expect(await screen.findByText('ana@example.com')).toBeInTheDocument();
    expect(queryClient.getQueryData(['theirs'])).toBeUndefined();
  });

  it('does not save before knowing who is signed in here', async () => {
    let answer;
    const known = new Promise((resolve) => (answer = resolve));
    server.use(http.post('/api/auth/refresh', () => known));
    renderWithProviders(<AppRoutes />, { route: LINK });

    const save = await screen.findByRole('button', { name: 'Save and sign in' });
    expect(save).toBeDisabled();
    answer(unauthorized());
    await waitFor(() => expect(save).toBeEnabled());
  });

  it('checks both passwords before calling the server', async () => {
    const sent = accepts();
    renderWithProviders(<AppRoutes />, { route: LINK });

    await choose('one of my own', 'another');

    const again = screen.getByLabelText(/^Repeat/);
    expect(again).toHaveAccessibleDescription('The passwords do not match.');
    expect(again).toHaveFocus();
    expect(sent).toEqual([]);
  });

  it('explains a weak password on its field', async () => {
    server.use(http.post('/api/auth/password-link', () => apiError(400, 'weak_password')));
    renderWithProviders(<AppRoutes />, { route: LINK });

    await choose('1234567890');

    const password = screen.getByLabelText(/^New password/);
    await waitFor(() => expect(password).toHaveAccessibleDescription(/too weak/));
    expect(password).toHaveFocus();
  });

  it.each([
    ['method_off', 403, 'Signing in with a password is turned off.'],
    ['rate_limited', 429, 'Too many attempts.'],
    ['something_else', 500, 'The password could not be saved.'],
  ])('explains a %s answer and keeps the link', async (code, status, message) => {
    server.use(http.post('/api/auth/password-link', () => apiError(status, code)));
    renderWithProviders(<AppRoutes />, { route: LINK });

    await choose();
    expect(await screen.findByRole('alert')).toHaveTextContent(message);

    accepts();
    await userEvent.click(screen.getByRole('button', { name: 'Save and sign in' }));
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
  });

  it('says that a used link no longer works, and leads to the sign-in page', async () => {
    server.use(http.post('/api/auth/password-link', () => apiError(400, 'invalid_link')));
    renderWithProviders(<AppRoutes />, { route: LINK });

    await choose();

    await waitFor(async () => expect(await uselessLink()).toHaveFocus());
    expect(screen.queryByLabelText(/^New password/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('link', { name: 'Go to sign in' }));
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('says so without a token', async () => {
    renderWithProviders(<AppRoutes />, { route: '/activate' });

    expect(await uselessLink()).toBeInTheDocument();
  });

  it('takes another link opened over the same page', async () => {
    const sent = accepts();
    function Another() {
      const navigate = useNavigate();
      return <button onClick={() => navigate('/activate#second')}>another link</button>;
    }
    const { router } = renderWithProviders(
      <>
        <Another />
        <AppRoutes />
      </>,
      { route: '/activate' },
    );
    await uselessLink();

    await userEvent.click(screen.getByRole('button', { name: 'another link' }));
    await choose();

    await screen.findByRole('heading', { name: 'Overview' });
    expect(sent).toEqual([{ token: 'second', password: 'one of my own' }]);
    expect(router.location.hash).toBe('');
  });
});
