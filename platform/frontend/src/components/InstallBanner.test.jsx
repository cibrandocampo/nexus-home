import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { checkInstalled } from '../pwa/installPrompt';
import { android, browser, fireInstallPrompt, iphone, relatedApps, UA } from '../test/install';
import { renderWithProviders } from '../test/render';
import { server, withSession } from '../test/server';

const DAY = 24 * 60 * 60 * 1000;
const banner = () => screen.queryByRole('region', { name: 'Install the app' });

async function signIn() {
  renderWithProviders(<AppRoutes />, { route: '/login' });
  await screen.findByRole('button', { name: /continue/i });
}

async function inApp() {
  server.use(withSession());
  renderWithProviders(<AppRoutes />);
  await screen.findByRole('heading', { name: 'Overview' });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  relatedApps(undefined);
});

describe('install banner', () => {
  it('is not offered on a computer', async () => {
    browser();
    await signIn();
    expect(banner()).toBeNull();
  });

  it('is not offered in the installed app', async () => {
    browser({ ua: UA.androidChrome, matches: ['(display-mode: standalone)'] });
    await signIn();
    expect(banner()).toBeNull();
  });

  it('sits still below the brand on the sign-in screen', async () => {
    iphone();
    await signIn();
    const region = banner();
    expect(region).toBeInTheDocument();
    expect(within(region).getByText('Install nexusHome')).toBeInTheDocument();
    expect(
      within(region).getByText('Opens like an app, from your home screen'),
    ).toBeInTheDocument();
    expect(document.querySelector('[data-install-banner-sticky]')).toBeNull();
  });

  it('sticks under the header inside the app, and gives its height to the scroll padding', async () => {
    android();
    await inApp();
    expect(banner()).toBeInTheDocument();
    expect(document.querySelector('[data-install-banner-sticky]')).not.toBeNull();
    expect(document.documentElement.style.getPropertyValue('--install-banner-h')).toMatch(/px$/);
  });

  it('goes away once the app is installed', async () => {
    android();
    await signIn();
    expect(banner()).toBeInTheDocument();
    act(() => {
      window.dispatchEvent(new Event('appinstalled'));
    });
    expect(banner()).toBeNull();
  });

  it('"Not now" hides it for seven days and hands the focus to the page', async () => {
    const user = userEvent.setup();
    iphone();
    await signIn();
    await user.click(screen.getByRole('button', { name: 'Not now' }));
    expect(banner()).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('main'));

    vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 7 * DAY);
    act(() => {
      window.dispatchEvent(new Event('beforeinstallprompt', { cancelable: true }));
    });
    expect(banner()).toBeInTheDocument();
  });

  it('waits for Chrome to say whether the app is installed, then stays away if it is', async () => {
    android();
    let answer;
    relatedApps(() => new Promise((resolve) => (answer = resolve)));
    checkInstalled();
    await signIn();
    expect(banner()).toBeNull();
    await act(async () => answer([{ platform: 'webapp' }]));
    expect(banner()).toBeNull();
  });

  it('shows up once Chrome says it is not installed', async () => {
    android();
    let answer;
    relatedApps(() => new Promise((resolve) => (answer = resolve)));
    checkInstalled();
    await signIn();
    await act(async () => answer([]));
    expect(banner()).toBeInTheDocument();
  });

  it("Install opens Chrome's dialog when it offers one", async () => {
    const user = userEvent.setup();
    android();
    const event = fireInstallPrompt();
    await signIn();
    await user.click(screen.getByRole('button', { name: 'Install' }));
    await waitFor(() => expect(event.prompt).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('Install on an iPhone opens the steps', async () => {
    const user = userEvent.setup();
    iphone();
    await signIn();
    await user.click(screen.getByRole('button', { name: 'Install' }));
    expect(
      await screen.findByRole('dialog', { name: 'Add nexusHome to your home screen' }),
    ).toBeInTheDocument();
  });
});
