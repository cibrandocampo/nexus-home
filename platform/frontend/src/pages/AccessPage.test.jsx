import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { accessSettings, apiError, makeUser, server, withSession } from '../test/server';

const NAMES = ['Sign in', 'Self-registration', 'Self-registration and access'];

// The page for an administrator over a server that keeps what is sent to it.
async function open(levels, accounts, sso) {
  const kept = { settings: accessSettings(levels, accounts, sso), sent: [] };
  server.use(
    withSession(makeUser({ role: 'admin' })),
    http.get('/api/settings/access', () => HttpResponse.json(kept.settings)),
    http.patch('/api/settings/access', async ({ request }) => {
      const change = await request.json();
      kept.sent.push(change);
      Object.assign(kept.settings.levels, change);
      return HttpResponse.json(kept.settings);
    }),
  );
  renderWithProviders(<AppRoutes />, { route: '/settings/access' });
  await screen.findByRole('region', { name: 'Code by email' });
  return kept;
}

const box = (name, method = 'Code by email') =>
  screen.getByRole('checkbox', { name: `${name}, ${method}`, hidden: true });
const ticks = () => NAMES.map((name) => box(name).checked);

describe('AccessPage', () => {
  it('is not found for a user', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />, { route: '/settings/access' });

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it.each([
    ['off', [false, false, false]],
    ['login', [true, false, false]],
    ['signup', [true, true, false]],
    ['signup_access', [true, false, true]],
  ])('shows the level %s', async (level, expected) => {
    await open({ otp: level });

    expect(ticks()).toEqual(expected);
    // Registering needs signing in.
    expect(box('Self-registration').disabled).toBe(level === 'off');
    expect(box('Self-registration and access').disabled).toBe(level === 'off');
    expect(box('Sign in')).toBeEnabled();
    expect(box('Self-registration')).toHaveAccessibleDescription(/an administrator lets them in/);
  });

  it('has nobody register with a password', async () => {
    await open();

    const password = screen.getByRole('region', { name: 'Password' });
    expect(within(password).getAllByRole('checkbox')).toEqual([box('Sign in', 'Password')]);
  });

  it('cannot turn on SSO without its connection data, and says where to learn how', async () => {
    await open();

    const sso = within(screen.getByRole('region', { name: 'SSO' }));
    expect(sso.getByText(/Not set up on the server/)).toBeInTheDocument();
    expect(sso.getByRole('link', { name: 'How to do it' })).toHaveAttribute(
      'href',
      expect.stringMatching(/docs\/nas-login\.md$/),
    );
    expect(sso.getAllByRole('checkbox')).toHaveLength(3);
    for (const option of sso.getAllByRole('checkbox')) expect(option).toBeDisabled();
  });

  it('turns on SSO, and warns that registering with it opens the doors', async () => {
    const kept = await open({ sso: 'login' }, {}, true);

    expect(screen.queryByText(/Not set up on the server/)).not.toBeInTheDocument();
    const access = box('Self-registration and access', 'SSO');
    expect(access).toHaveAccessibleDescription(/that includes opening the doors/);
    expect(box('Self-registration and access')).not.toHaveAccessibleDescription(/doors/);
    await userEvent.click(access);

    await waitFor(() => expect(kept.sent).toEqual([{ sso: 'signup_access' }]));
    expect(access).toBeChecked();
  });

  it('says so when the connection data are gone meanwhile', async () => {
    await open({ sso: 'login' }, { sso: 0 }, true);
    server.use(http.patch('/api/settings/access', () => apiError(422, 'sso_not_configured')));

    await userEvent.click(box('Self-registration', 'SSO'));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The server does not have the connection data for SSO.',
    );
  });

  it('changes a level with each tick; the two kinds of registration exclude each other', async () => {
    const kept = await open({ otp: 'off' }, { otp: 0 });

    await userEvent.click(box('Sign in'));
    await waitFor(() => expect(ticks()).toEqual([true, false, false]));
    await userEvent.click(box('Self-registration'));
    await waitFor(() => expect(ticks()).toEqual([true, true, false]));
    await userEvent.click(box('Self-registration and access'));
    await waitFor(() => expect(ticks()).toEqual([true, false, true]));
    await userEvent.click(box('Self-registration and access'));
    await waitFor(() => expect(ticks()).toEqual([true, false, false]));
    await userEvent.click(box('Sign in')); // nobody uses it: no question
    await waitFor(() => expect(ticks()).toEqual([false, false, false]));

    await waitFor(() =>
      expect(kept.sent).toEqual(
        ['login', 'signup', 'signup_access', 'login', 'off'].map((otp) => ({ otp })),
      ),
    );
    expect(box('Sign in')).toHaveFocus();
  });

  it('sends quick changes in order, and asks once for what was kept', async () => {
    const kept = await open({ otp: 'login' });
    let reads = 0;
    const answers = [];
    server.use(
      http.get('/api/settings/access', () => {
        reads += 1;
        return HttpResponse.json(kept.settings);
      }),
      http.patch('/api/settings/access', async ({ request }) => {
        kept.sent.push(await request.json());
        await new Promise((resolve) => answers.push(resolve));
        Object.assign(kept.settings.levels, kept.sent.at(-1));
        return HttpResponse.json(kept.settings);
      }),
    );

    await userEvent.click(box('Self-registration'));
    await userEvent.click(box('Self-registration and access'));
    await waitFor(() => expect(answers).toHaveLength(1));
    // The second one waits for the first, and the page already shows it.
    expect(kept.sent).toEqual([{ otp: 'signup' }]);
    expect(ticks()).toEqual([true, false, true]);

    answers[0]();
    await waitFor(() => expect(answers).toHaveLength(2));
    expect(kept.sent[1]).toEqual({ otp: 'signup_access' });
    expect(reads).toBe(0); // the first answer would bring back the previous level
    expect(ticks()).toEqual([true, false, true]);

    answers[1]();
    await waitFor(() => expect(reads).toBe(1));
    expect(ticks()).toEqual([true, false, true]);
  });

  it('asks before turning off a way that accounts use', async () => {
    const kept = await open();

    await userEvent.click(box('Sign in', 'Password'));
    let dialog = await screen.findByRole('dialog', { name: 'Turn off' });
    expect(dialog).toHaveTextContent('Turn off Password? 2 accounts sign in that way');
    expect(box('Sign in', 'Password')).toBeChecked();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(box('Sign in', 'Password')).toHaveFocus());
    expect(kept.sent).toEqual([]);

    await userEvent.click(box('Sign in', 'Password'));
    dialog = await screen.findByRole('dialog', { name: 'Turn off' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Turn off' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(kept.sent).toEqual([{ password: 'off' }]);
    expect(box('Sign in', 'Password')).not.toBeChecked();
    await waitFor(() => expect(box('Sign in', 'Password')).toHaveFocus());
  });

  it('explains in the dialog why a way cannot be turned off, and leaves it on', async () => {
    await open();
    server.use(http.patch('/api/settings/access', () => apiError(409, 'last_admin')));

    await userEvent.click(box('Sign in'));
    const dialog = await screen.findByRole('dialog', { name: 'Turn off' });
    expect(dialog).toHaveTextContent('1 account signs in that way');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Turn off' }));

    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent('At least one administrator able to sign in must remain.');
    expect(alert).toHaveFocus();
    await waitFor(() => expect(box('Sign in')).toBeChecked());
  });

  it('puts a tick back when it could not be saved', async () => {
    await open();
    server.use(http.patch('/api/settings/access', () => apiError(500, 'internal_error')));

    await userEvent.click(box('Self-registration'));

    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong.');
    await waitFor(() => expect(box('Self-registration')).not.toBeChecked());
  });

  it('says why it cannot be read', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/settings/access', () => apiError(500, 'internal_error')),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings/access' });

    expect(await screen.findByRole('alert')).toHaveTextContent('Unexpected error.');
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });
});
