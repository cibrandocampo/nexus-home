import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';

import App, { AppRoutes } from './App';
import { makeDevice } from './test/devices';
import { renderWithProviders } from './test/render';
import { makeUser, server, withSession } from './test/server';

describe('App', () => {
  it('shows the home page inside the shell to a user with a session', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'nexusHome' })).toBeInTheDocument();
  });

  it('sends visitors without a session to the login page', async () => {
    renderWithProviders(<AppRoutes />);

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('shows a not-found page with a way home', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />, { route: '/nowhere' });

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('link', { name: 'Go to the home page' }));
    expect(screen.getByRole('heading', { name: 'Overview' })).toBeInTheDocument();
  });

  it.each([
    ['/admin/users', '/settings/users', 'Users'],
    ['/admin/devices', '/devices', 'Devices'],
    ['/admin/devices/7', '/devices/7', 'Shed'],
    ['/admin/firmware', '/devices/firmware', 'Firmware'],
  ])('sends the old %s to %s', async (old, now, heading) => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/users', () => HttpResponse.json({ items: [], total: 0, page: 1, size: 20 })),
      http.get('/api/devices/scan-ranges', () => HttpResponse.json({ ranges: [] })),
      http.get('/api/devices/7', () => HttpResponse.json(makeDevice({ id: 7, name: 'Shed' }))),
      http.get('/api/devices/7/settings', () => HttpResponse.json({})),
      http.get('/api/firmware', () => HttpResponse.json({ items: [] })),
    );
    const { router } = renderWithProviders(<AppRoutes />, { route: old });

    // Wait for the page itself, not just the address: a test that ends while the page still
    // loads leaves React updates running outside act().
    expect(await screen.findByRole('heading', { name: heading, level: 1 })).toBeInTheDocument();
    // The location spy records the address in an effect, which may land just after the page.
    await waitFor(() => expect(router.location.pathname).toBe(now));
  });

  it('opens the firmware catalogue at /devices/firmware, not a device called "firmware"', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/firmware', () => HttpResponse.json({ items: [] })),
    );
    renderWithProviders(<AppRoutes />, { route: '/devices/firmware' });

    expect(await screen.findByRole('heading', { name: 'Firmware', level: 1 })).toBeInTheDocument();
  });

  it('opens the settings page to a user', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    expect(await screen.findByRole('heading', { name: 'Settings', level: 1 })).toBeInTheDocument();
  });

  it('keeps user management for administrators', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />, { route: '/settings/users' });

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('switches the colour scheme and saves it in the profile (welcome step)', async () => {
    let saved;
    server.use(
      withSession(makeUser({ first_name: '', last_name: '' })),
      http.patch('/api/auth/me', async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json(makeUser({ first_name: '', last_name: '', theme: saved.theme }));
      }),
    );
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Colour scheme' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Dark' }));

    expect(document.documentElement).toHaveAttribute('data-mantine-color-scheme', 'dark');
    expect(localStorage.getItem('app-color-scheme')).toBe('dark');
    await vi.waitFor(() => expect(saved).toEqual({ theme: 'dark' }));
  });

  it('marks the active colour scheme in the menu', async () => {
    localStorage.setItem('app-color-scheme', 'dark');
    renderWithProviders(<AppRoutes />);

    await userEvent.click(await screen.findByRole('button', { name: 'Colour scheme' }));

    const items = await screen.findAllByRole('menuitem');
    const current = items.filter((item) => item.getAttribute('aria-current') === 'true');
    expect(items).toHaveLength(3);
    expect(current.map((item) => item.textContent)).toEqual(['Dark']);
  });

  it('applies the colour scheme saved in this browser on load', () => {
    localStorage.setItem('app-color-scheme', 'dark');

    renderWithProviders(<AppRoutes />);

    expect(document.documentElement).toHaveAttribute('data-mantine-color-scheme', 'dark');
  });

  it('renders the whole app with its own providers and router', async () => {
    window.history.pushState({}, '', '/');
    render(<App />);

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });
});
