import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { makeUser, server, userPage, withSession } from '../test/server';

const nav = () => screen.findByRole('navigation', { name: 'Main' });
const TABS = ['Overview', 'Devices', 'History', 'Profile', 'Settings'];

describe('BottomNav', () => {
  it.each(['user', 'admin'])(
    'shows the five tabs in order to a %s, Overview current',
    async (role) => {
      server.use(withSession(makeUser({ role })));
      renderWithProviders(<AppRoutes />);

      const links = within(await nav()).getAllByRole('link');
      expect(links.map((link) => link.textContent)).toEqual(TABS);
      expect(links.map((link) => link.getAttribute('href'))).toEqual([
        '/',
        '/devices',
        '/history',
        '/profile',
        '/settings',
      ]);
      expect(links[0]).toHaveAttribute('aria-current', 'page');
      expect(links.slice(1).every((link) => !link.hasAttribute('aria-current'))).toBe(true);
    },
  );

  it.each([
    ['/devices', 'Devices', 1],
    ['/devices/5', 'Devices', 1],
    ['/devices/firmware', 'Devices', 1],
    ['/devices/5/history', 'History', 2],
    ['/history', 'History', 2],
    ['/profile', 'Profile', 3],
    ['/settings', 'Settings', 4],
    ['/settings/users', 'Settings', 4],
    ['/settings/access', 'Settings', 4],
  ])('marks the tab of %s and moves the tile under it', async (route, tab, index) => {
    server.use(withSession(makeUser({ role: 'admin' })));
    renderWithProviders(<AppRoutes />, { route });

    const bar = await nav();
    expect(within(bar).getByRole('link', { name: tab })).toHaveAttribute('aria-current', 'page');
    expect(within(bar).getAllByRole('link', { current: 'page' })).toHaveLength(1);
    const tile = bar.querySelector('[data-nav-indicator]');
    expect(tile.style.getPropertyValue('--tab')).toBe(String(index));
    expect(tile).not.toHaveAttribute('data-hidden');
  });

  it('hides the tile on a page no tab owns', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />, { route: '/nowhere' });

    const bar = await nav();
    expect(within(bar).queryAllByRole('link', { current: 'page' })).toHaveLength(0);
    expect(bar.querySelector('[data-nav-indicator]')).toHaveAttribute('data-hidden');
  });

  it('keeps every label rendered, and a heavier icon on the current tab', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);

    const links = within(await nav()).getAllByRole('link');
    for (const link of links) expect(within(link).getByText(link.textContent)).toBeVisible();
    expect(links[0].querySelector('svg')).toHaveAttribute('stroke-width', '2.5');
    expect(links[1].querySelector('svg')).toHaveAttribute('stroke-width', '2');
  });

  it('moves the current tab after navigating', async () => {
    server.use(withSession());
    const { router } = renderWithProviders(<AppRoutes />);

    await nav();
    await userEvent.click(screen.getByRole('link', { name: 'Profile' }));

    await waitFor(() => expect(router.location.pathname).toBe('/profile'));
    await waitFor(() =>
      expect(screen.getByRole('link', { name: 'Profile' })).toHaveAttribute('aria-current', 'page'),
    );
    expect(document.querySelector('[data-nav-indicator]').style.getPropertyValue('--tab')).toBe(
      '3',
    );
  });

  it('hides while the on-screen keyboard is open', async () => {
    const listeners = {};
    const viewport = {
      height: window.innerHeight,
      addEventListener: (type, fn) => (listeners[type] = fn),
      removeEventListener: () => {},
    };
    Object.defineProperty(window, 'visualViewport', { value: viewport, configurable: true });
    server.use(withSession());
    renderWithProviders(<AppRoutes />);
    await nav();

    viewport.height = window.innerHeight - 300;
    act(() => listeners.resize());

    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
    viewport.height = window.innerHeight;
    act(() => listeners.resize());
    expect(await nav()).toBeInTheDocument();
    delete window.visualViewport;
  });

  it('stays visible while the page is pinch-zoomed', async () => {
    const viewport = {
      height: window.innerHeight / 2,
      scale: 2,
      addEventListener: () => {},
      removeEventListener: () => {},
    };
    Object.defineProperty(window, 'visualViewport', { value: viewport, configurable: true });
    server.use(withSession());
    renderWithProviders(<AppRoutes />);

    expect(await nav()).toBeInTheDocument();
    delete window.visualViewport;
  });

  it('leaves the content bottom reserve to its class (no inline padding overrides it)', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);

    const content = (await screen.findByRole('heading', { name: 'Overview' })).closest('main > *');
    expect(content.className).toMatch(/content/);
    expect(content.style.paddingBottom).toBe('');
    expect(content.style.paddingBlock).toBe('');
  });

  // Re-applying the saved colour scheme on every render made Mantine switch every CSS transition
  // off for a moment on each navigation, which cut the tile animation.
  it('keeps CSS transitions on while navigating', async () => {
    const appendChild = vi.spyOn(document.head, 'appendChild');
    server.use(withSession());
    const { router } = renderWithProviders(<AppRoutes />);
    await nav();
    appendChild.mockClear();

    await userEvent.click(screen.getByRole('link', { name: 'Profile' }));

    await waitFor(() => expect(router.location.pathname).toBe('/profile'));
    const disabling = appendChild.mock.calls.filter(([node]) =>
      node.hasAttribute?.('data-mantine-disable-transition'),
    );
    expect(disabling).toEqual([]);
    appendChild.mockRestore();
  });

  it.each([
    [1, 'Settings, 1 person is waiting for approval'],
    [2, 'Settings, 2 people are waiting for approval'],
  ])('tells an administrator that %s wait for approval', async (total, name) => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/users', ({ request }) => {
        expect(new URL(request.url).searchParams.getAll('state')).toEqual(['waiting']);
        return HttpResponse.json(userPage([], total));
      }),
    );
    renderWithProviders(<AppRoutes />);

    expect(await within(await nav()).findByRole('link', { name })).toBeInTheDocument();
  });

  it('never asks who waits for a user', async () => {
    const asked = vi.fn(() => HttpResponse.json(userPage([], 3)));
    server.use(withSession(), http.get('/api/users', asked));
    renderWithProviders(<AppRoutes />);

    await screen.findByRole('heading', { name: 'Overview' });
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
    expect(within(await nav()).getByRole('link', { name: 'Settings' })).toBeInTheDocument();
    expect(asked).not.toHaveBeenCalled();
  });
});
