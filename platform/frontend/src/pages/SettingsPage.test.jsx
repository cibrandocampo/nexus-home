import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { apiError, makeUser, server, slowHealth, systemStatus, withSession } from '../test/server';
import { ever } from '../test/watch';

const ADMIN = {
  email_configured: true,
  scan_ranges: ['10.1.2.0/23'],
  device_base_url: 'http://10.1.2.5:8000',
  push_ready: true,
  push_blocked: null,
};

// The rows on show of the status, as [term, value].
function rows(name) {
  const section = screen.getByRole('region', { name });
  return within(section)
    .getAllByRole('term')
    .map((term) => [term.textContent, term.nextElementSibling.textContent]);
}

// The services, as [name, value].
const services = () =>
  within(screen.getByRole('region', { name: 'Services' }))
    .getAllByRole('listitem')
    .map((item) => [...item.querySelectorAll('p')].map((p) => p.textContent));

const more = (name = 'Show more') => userEvent.click(screen.getByRole('button', { name }));

function show(user, status = systemStatus()) {
  server.use(
    withSession(user),
    http.get('/api/system/status', () => HttpResponse.json(status)),
  );
  return renderWithProviders(<AppRoutes />, { route: '/settings' });
}

describe('settings page', () => {
  beforeEach(() => {
    // Only Date is faked: the relative times read "now" from it.
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T12:00:00Z') });
  });
  afterEach(() => vi.useRealTimers());

  it('shows a user the platform status, without services or users', async () => {
    show(makeUser({ role: 'user', timezone: 'Europe/Madrid' }));

    expect(await screen.findByRole('region', { name: 'Platform status' })).toBeInTheDocument();
    const SHORT = [
      ['Version', '1.4.0'],
      ['Devices', '2 of 2 online'],
      ['Latest release, Garage controller', '2.0.6'],
    ];
    expect(rows('Platform status')).toEqual(SHORT);
    const button = screen.getByRole('button', { name: 'Show more' });
    expect(button).toHaveAttribute('aria-expanded', 'false');

    await more();
    expect(button).toHaveAccessibleName('Show less');
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(document.getElementById(button.getAttribute('aria-controls'))).toBeVisible();
    expect(rows('Platform status')).toEqual([
      ...SHORT,
      ['Running since', 'Dec 14, 2026, 10:00 (3 hours ago)'],
      ['Push', '0 of 2 devices push their state'],
      ['Tracking', 'Push with a heartbeat every 60 s; other devices every 2 s'],
      ['Last firmware check', 'Dec 14, 2026, 12:55 (5 minutes ago)'],
      ['Result', 'OK'],
    ]);
    await more('Show less');
    expect(rows('Platform status')).toEqual(SHORT);
    expect(screen.queryByRole('region', { name: 'Services' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Users' })).not.toBeInTheDocument();
  });

  it('shows an admin the services and the way to the users', async () => {
    const { router } = show(
      makeUser({ role: 'admin', timezone: 'UTC' }),
      systemStatus({ admin: ADMIN }),
    );

    const section = await screen.findByRole('region', { name: 'Services' });
    await within(section).findByText('Not set up');
    expect(services()).toEqual([
      ['Email', 'Not set up'],
      ['Scanned networks', '10.1.2.0/23'],
      ['Firmware download address', 'http://10.1.2.5:8000'],
      ['Push from the boards', 'Ready'],
    ]);
    const users = screen.getByRole('link', { name: 'Users' });
    expect(users).toHaveAccessibleDescription('Who can sign in, and what each account may do.');
    // Users, then the status, then the services.
    const status = screen.getByRole('region', { name: 'Platform status' });
    expect(users.compareDocumentPosition(status)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(status.compareDocumentPosition(section)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);

    server.use(
      http.get('/api/users', () => HttpResponse.json({ items: [], total: 0, page: 1, size: 20 })),
    );
    await userEvent.click(users);
    expect(await screen.findByRole('heading', { name: 'Users', level: 1 })).toBeInTheDocument();
    expect(router.location.pathname).toBe('/settings/users');
  });

  it('says what an admin has not configured', async () => {
    show(
      makeUser({ role: 'admin' }),
      systemStatus({
        admin: {
          email_configured: false,
          scan_ranges: [],
          device_base_url: null,
          push_ready: false,
          push_blocked: 'device_base_url_missing',
        },
      }),
    );

    await screen.findByText('Push from the boards');
    expect(services().slice(1)).toEqual([
      ['Scanned networks', 'None'],
      ['Firmware download address', 'Not set — firmware updates unavailable'],
      ['Push from the boards', 'Not available: set DEVICE_BASE_URL'],
    ]);
  });

  it('says when the firmware was never checked and nothing is released', async () => {
    show(
      makeUser({ timezone: 'UTC' }),
      systemStatus({
        started_at: null,
        devices: { total: 3, online: 1, push: 0 },
        firmware: { checked_at: null, ok: null, error: null, latest: { garage: null } },
      }),
    );

    await screen.findByRole('region', { name: 'Platform status' });
    await more();
    expect(rows('Platform status')).toEqual([
      ['Version', '1.4.0'],
      ['Devices', '1 of 3 online'],
      ['Latest release, Garage controller', 'None yet'],
      ['Push', '0 of 3 devices push their state'],
      ['Tracking', 'Push with a heartbeat every 60 s; other devices every 2 s'],
      ['Last firmware check', 'Never checked'],
    ]);
    expect(screen.queryByText(/firmware check failed/)).not.toBeInTheDocument();
  });

  it.each([
    ['github_unreachable', 'GitHub could not be reached'],
    ['sync_failed', 'The catalogue could not be updated'],
    ['something_new', 'Error'],
    [null, 'Error'],
  ])('explains a failed firmware check (%s)', async (error, text) => {
    show(
      makeUser({ timezone: 'UTC' }),
      systemStatus({
        firmware: {
          checked_at: '2026-12-14T10:00:00Z',
          ok: false,
          error,
          latest: { garage: '2.0.6' },
        },
      }),
    );

    await screen.findByRole('region', { name: 'Platform status' });
    expect(screen.getByText(`The last firmware check failed: ${text}`)).toBeVisible(); // folded
    await more();
    expect(rows('Platform status')).toContainEqual(['Result', text]);
    expect(rows('Platform status')).toContainEqual([
      'Last firmware check',
      'Dec 14, 2026, 10:00 (2 hours ago)',
    ]);
  });

  it('waits for the status, in Spanish too', async () => {
    let answer;
    const answered = new Promise((resolve) => (answer = resolve));
    server.use(
      withSession(makeUser({ language: 'es', timezone: 'UTC' })),
      http.get('/api/system/status', async () => {
        await answered;
        return HttpResponse.json(systemStatus());
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    expect(await screen.findByRole('heading', { name: 'Ajustes', level: 1 })).toBeInTheDocument();
    expect(screen.getByLabelText('Cargando')).toBeInTheDocument();
    answer();
    expect(
      await screen.findByRole('region', { name: 'Estado de la plataforma' }),
    ).toBeInTheDocument();
    expect(rows('Estado de la plataforma')).toContainEqual(['Dispositivos', '2 de 2 en línea']);
  });

  it('says on the page when the status cannot be read, without a toast or more requests', async () => {
    let asked = 0;
    server.use(
      withSession(makeUser()),
      http.get('/api/system/status', () => {
        asked += 1;
        return apiError(500, 'internal_error');
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Unexpected error. Please try again.',
    );
    expect(screen.queryByLabelText('Loading')).not.toBeInTheDocument();
    expect(screen.getAllByRole('alert')).toHaveLength(1);
    expect(asked).toBe(1);
  });

  it('keeps accounts without a role out', async () => {
    show(makeUser({ role: 'none' }));

    expect(await screen.findByRole('heading', { name: 'Waiting for access' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Platform status' })).not.toBeInTheDocument();
  });
});

describe('users page', () => {
  it('leads back to the settings', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/users', () => HttpResponse.json({ items: [], total: 0, page: 1, size: 20 })),
    );
    const { router } = renderWithProviders(<AppRoutes />, { route: '/settings/users' });

    await userEvent.click(await screen.findByRole('link', { name: 'Back to settings' }));
    expect(router.location.pathname).toBe('/settings');
  });
});

describe('settings page, push', () => {
  it.each([
    ['device_base_url_not_ipv4', 'Not available: DEVICE_BASE_URL needs an IP address, not a name'],
    ['something_new', 'Not available'],
  ])('tells an admin why push is not available (%s)', async (blocked, text) => {
    show(
      makeUser({ role: 'admin' }),
      systemStatus({ admin: { ...ADMIN, push_ready: false, push_blocked: blocked } }),
    );

    await screen.findByText('Push from the boards');
    expect(services()).toContainEqual(['Push from the boards', text]);
  });

  it.each([
    [1, '1 device cannot send its state to the platform'],
    [2, '2 devices cannot send their state to the platform'],
  ])('tells everybody that boards cannot push (%i)', async (count, text) => {
    show(
      makeUser(),
      systemStatus({ devices: { total: 3, online: 3, push: 0, push_failing: count } }),
    );

    expect(await screen.findByText(text)).toBeVisible();
  });

  it('counts the devices that push', async () => {
    show(makeUser(), systemStatus({ devices: { total: 3, online: 3, push: 2 }, heartbeat_s: 30 }));

    await screen.findByRole('region', { name: 'Platform status' });
    await more();
    expect(rows('Platform status')).toContainEqual(['Push', '2 of 3 devices push their state']);
    expect(rows('Platform status')).toContainEqual([
      'Tracking',
      'Push with a heartbeat every 30 s; other devices every 2 s',
    ]);
  });
});

describe('settings page, connection problems', () => {
  it('never shows a connection problem as its own error, and the status comes back', async () => {
    let asked = 0;
    const alert = ever.alert();
    server.use(
      withSession(makeUser()),
      http.get('/api/system/status', () => {
        asked += 1;
        return asked === 1 ? HttpResponse.error() : HttpResponse.json(systemStatus());
      }),
      slowHealth(),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    expect(await screen.findByRole('region', { name: 'Platform status' })).toBeInTheDocument();
    expect(alert.stop()).toBe(false);
    expect(asked).toBe(2);
  });
});
