import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import { AppRoutes } from '../../App';
import { renderWithProviders } from '../../test/render';
import { apiError, makeUser, server, userPage, withSession } from '../../test/server';

const ago = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString();
const NEW = makeUser({
  id: 7,
  email: 'new@example.com',
  first_name: '',
  last_name: '',
  state: 'waiting',
  requested_at: ago(125),
});
const LUIS = makeUser({
  id: 8,
  email: 'luis@example.com',
  first_name: 'Luis',
  auth_method: 'password',
  state: 'waiting',
  requested_at: ago(3),
});

// The page for an administrator; `waiting` is the list the server has, which the tests change.
async function open(waiting = [NEW, LUIS]) {
  const list = { waiting };
  server.use(
    withSession(makeUser({ role: 'admin' })),
    http.get('/api/users', ({ request }) => {
      const asksWaiting = new URL(request.url).searchParams.get('state') === 'waiting';
      return HttpResponse.json(userPage(asksWaiting ? list.waiting : []));
    }),
  );
  list.client = renderWithProviders(<AppRoutes />, { route: '/settings/users' }).queryClient;
  await screen.findByRole('heading', { name: 'Users', level: 1 });
  return list;
}

const requests = () => screen.findByRole('region', { name: /^Waiting/ });
const press = async (name) => userEvent.click(await screen.findByRole('button', { name }));
const title = () => screen.getByRole('heading', { name: 'Users', level: 1 });

// Answers `action` on the first request and takes it off the list, as the server does.
const answer = (list, action, response) =>
  server.use(
    http.post(`/api/users/7/${action}`, () => {
      list.waiting = list.waiting.filter(({ id }) => id !== 7);
      return response();
    }),
  );

describe('WaitingUsers', () => {
  it('lists who waits, how they sign in and since when', async () => {
    await open();

    const [first, second] = within(await requests()).getAllByRole('listitem');
    expect(screen.getByRole('heading', { name: 'Waiting (2)' })).toBeInTheDocument();
    expect(first).toHaveTextContent('new@example.comCode by emailAsked 2 hours ago');
    expect(second).toHaveTextContent('Luis Pérezluis@example.comPasswordAsked 3 minutes ago');
  });

  it('says as whom a person with SSO signs in', async () => {
    await open([{ ...NEW, auth_method: 'sso', external_username: 'new.nas' }]);

    expect(within(await requests()).getByText('SSO, as new.nas')).toBeInTheDocument();
  });

  it('does not take the focus when the list arrives', async () => {
    await open();
    await requests();

    expect(document.body).toHaveFocus();
  });

  it('is not there when nobody waits', async () => {
    await open([]);

    expect(await screen.findByText('No users match these filters.')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /^Waiting/ })).not.toBeInTheDocument();
  });

  it('approves in one click and leaves the focus on the page', async () => {
    const list = await open();
    answer(list, 'approve', () => HttpResponse.json({ ...NEW, state: 'active', link_sent: null }));

    await press('Approve new@example.com');

    expect(await screen.findByText('new@example.com can sign in now.')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Waiting (1)' })).toBeInTheDocument();
    expect(title()).toHaveFocus();
  });

  it('says when the approved person did not get their link', async () => {
    const list = await open();
    answer(list, 'approve', () =>
      HttpResponse.json({ ...NEW, state: 'unfinished', link_sent: false }),
    );

    await press('Approve new@example.com');

    expect(
      await screen.findByText(/^Saved, but the email to new@example.com could not be sent/),
    ).toBeInTheDocument();
  });

  it('asks before rejecting', async () => {
    const list = await open([NEW]);
    answer(list, 'reject', () => new HttpResponse(null, { status: 204 }));

    await press('Reject new@example.com');
    let dialog = await screen.findByRole('dialog', { name: 'Reject request' });
    expect(
      within(dialog).getByText(
        'Reject new@example.com? The request is deleted. They can ask again.',
      ),
    ).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Reject new@example.com' })).toHaveFocus(),
    );
    expect(list.waiting).toHaveLength(1);

    await press('Reject new@example.com');
    dialog = await screen.findByRole('dialog', { name: 'Reject request' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reject' }));

    expect(await screen.findByText('Request from new@example.com rejected.')).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: /^Waiting/ })).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(title()).toHaveFocus());
  });

  it.each(['approve', 'reject'])('says that somebody else was first to %s', async (action) => {
    const list = await open();
    answer(list, action, () => apiError(404, 'user_not_found'));

    if (action === 'approve') await press('Approve new@example.com');
    else {
      await press('Reject new@example.com');
      await press('Reject');
    }

    expect(
      await screen.findByText('Somebody had already answered this request.'),
    ).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Waiting (1)' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await waitFor(() => expect(title()).toHaveFocus());
  });

  describe('when another administrator answers a request', () => {
    // What the next look at the list does, a minute later at most.
    const answeredElsewhere = async (list) => {
      list.waiting = list.waiting.filter(({ id }) => id !== 7);
      await act(() => list.client.refetchQueries({ queryKey: ['users', 'waiting'] }));
      await waitFor(() => expect(screen.queryByText('new@example.com')).not.toBeInTheDocument());
    };

    it.each(['Approve', 'Reject'])('keeps the focus that was on %s in the page', async (name) => {
      const list = await open();
      const button = await screen.findByRole('button', { name: `${name} new@example.com` });
      act(() => button.focus());

      await answeredElsewhere(list);

      expect(button).not.toBeInTheDocument();
      expect(title()).toHaveFocus();
    });

    it('leaves the focus where it is if it was not on that request', async () => {
      const list = await open();
      const button = await screen.findByRole('button', { name: 'Reject new@example.com' });
      act(() => button.focus());
      const search = screen.getByRole('textbox', { name: 'Search' });
      act(() => search.focus());

      await answeredElsewhere(list);

      expect(search).toHaveFocus();
    });

    it('keeps the focus that was on why the only request could not be approved', async () => {
      const list = await open([NEW]);
      server.use(http.post('/api/users/7/approve', () => apiError(503, 'email_not_configured')));
      await press('Approve new@example.com');
      expect(await screen.findByRole('alert')).toHaveFocus();

      await answeredElsewhere(list);

      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
      expect(title()).toHaveFocus();
    });

    it('keeps it in the page after closing the question', async () => {
      const list = await open();
      await press('Reject new@example.com');
      const dialog = await screen.findByRole('dialog', { name: 'Reject request' });

      await answeredElsewhere(list);
      await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));

      await waitFor(() => expect(title()).toHaveFocus());
    });
  });

  it('explains any other failure and keeps the request', async () => {
    await open();
    server.use(
      http.post('/api/users/7/approve', () => apiError(503, 'email_not_configured')),
      http.post('/api/users/7/reject', () => apiError(500, 'internal_error')),
    );

    await press('Approve new@example.com');
    const alert = await within(await requests()).findByRole('alert');
    expect(alert.closest('li')).toHaveTextContent('new@example.com');
    expect(alert).toHaveTextContent(/^Email is not set up/);
    expect(alert).toHaveFocus();

    await press('Reject new@example.com');
    const dialog = await screen.findByRole('dialog', { name: 'Reject request' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reject' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Something went wrong.');
    expect(screen.getByRole('heading', { name: 'Waiting (2)', hidden: true })).toBeInTheDocument();
  });
});
