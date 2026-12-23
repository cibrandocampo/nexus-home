import { act } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { android, browser, fireInstallPrompt, iphone, relatedApps, UA } from '../test/install';
import {
  canInstall,
  checkInstalled,
  getInstalledCheck,
  getPlatform,
  hasNativePrompt,
  isInstalledThisSession,
  isMobile,
  isStandalone,
  triggerNativePrompt,
  waitForNativePrompt,
} from './installPrompt';
import { getVersion } from './installStore';

const secure = (value) =>
  Object.defineProperty(window, 'isSecureContext', { configurable: true, value });

afterEach(() => {
  vi.restoreAllMocks();
  delete window.isSecureContext;
  vi.useRealTimers();
  relatedApps(undefined);
  Object.defineProperty(navigator, 'userAgentData', { configurable: true, value: undefined });
});

describe('platform', () => {
  it.each([
    ['Android Chrome', { ua: UA.androidChrome }, 'android-chromium', true],
    ['Android Firefox', { ua: UA.androidFirefox }, 'firefox-android', true],
    ['iPhone Safari', { ua: UA.iphoneSafari }, 'ios', true],
    ['iPhone Chrome', { ua: UA.iphoneChrome }, 'ios', true],
    ['iPad (a Mac with touch)', { ua: UA.ipad, touchPoints: 5 }, 'ios', true],
    ['a Mac', { ua: UA.ipad }, 'other', false],
    ['desktop Chrome', { ua: UA.desktopChrome }, 'other', false],
    ['a mobile UA-CH hint', { ua: UA.desktopChrome, mobileHint: true }, 'other', true],
  ])('%s', (_name, options, platform, mobile) => {
    browser(options);
    expect(getPlatform()).toBe(platform);
    expect(isMobile()).toBe(mobile);
  });

  it('counts a large Android tablet (desktop site) once Chrome offers to install on a touch screen', () => {
    browser({ ua: UA.desktopChrome, matches: ['(pointer: coarse)'] });
    expect(isMobile()).toBe(false);
    fireInstallPrompt();
    expect(isMobile()).toBe(true);
  });

  it('not a desktop with a mouse, even when Chrome offers to install', () => {
    browser({ ua: UA.desktopChrome });
    fireInstallPrompt();
    expect(isMobile()).toBe(false);
  });
});

describe('standalone', () => {
  it('in an installed app window', () => {
    browser({ matches: ['(display-mode: standalone)'] });
    expect(isStandalone()).toBe(true);
  });

  it("on iOS's home-screen app", () => {
    iphone();
    Object.defineProperty(navigator, 'standalone', { configurable: true, value: true });
    expect(isStandalone()).toBe(true);
    delete navigator.standalone;
  });

  it('not in a browser tab', () => {
    android();
    expect(isStandalone()).toBe(false);
  });
});

describe("Chrome's install dialog", () => {
  it('keeps the event, deferred, and says so', () => {
    android();
    const before = getVersion();
    const event = fireInstallPrompt();
    expect(event.defaultPrevented).toBe(true);
    expect(hasNativePrompt()).toBe(true);
    expect(getVersion()).toBeGreaterThan(before);
  });

  it('drops it once the app is installed', () => {
    android();
    fireInstallPrompt();
    window.dispatchEvent(new Event('appinstalled'));
    expect(hasNativePrompt()).toBe(false);
    expect(isInstalledThisSession()).toBe(true);
    expect(canInstall()).toBe(false);
  });

  it('prompts once, then has nothing left to prompt', async () => {
    android();
    const event = fireInstallPrompt('dismissed');
    await expect(triggerNativePrompt()).resolves.toEqual({ outcome: 'dismissed' });
    expect(event.prompt).toHaveBeenCalledTimes(1);
    await expect(triggerNativePrompt()).rejects.toThrow('No captured beforeinstallprompt');
  });

  it('waits for the event on Android Chrome in a secure context', async () => {
    android();
    secure(true);
    const waiting = waitForNativePrompt();
    fireInstallPrompt();
    await expect(waiting).resolves.toBe(true);
  });

  it('gives up after a moment when it does not come', async () => {
    vi.useFakeTimers();
    android();
    secure(true);
    const waiting = waitForNativePrompt();
    vi.advanceTimersByTime(1500);
    await expect(waiting).resolves.toBe(false);
  });

  it('answers at once where it never comes', async () => {
    iphone();
    await expect(waitForNativePrompt()).resolves.toBe(false);
    android();
    secure(false);
    await expect(waitForNativePrompt()).resolves.toBe(false);
  });

  it('answers at once when it is already there', async () => {
    iphone();
    fireInstallPrompt();
    await expect(waitForNativePrompt()).resolves.toBe(true);
  });
});

describe('already installed (getInstalledRelatedApps)', () => {
  async function check() {
    await act(async () => {
      checkInstalled();
      await Promise.resolve();
      await Promise.resolve();
    });
  }

  it('without the API: not known, offered', async () => {
    android();
    await check();
    expect(getInstalledCheck()).toBe('unknown');
    expect(canInstall()).toBe(true);
  });

  it('installed: never offered', async () => {
    android();
    relatedApps(() => Promise.resolve([{ platform: 'webapp' }]));
    await check();
    expect(getInstalledCheck()).toBe('installed');
    expect(canInstall()).toBe(false);
  });

  it('not installed: offered', async () => {
    android();
    relatedApps(() => Promise.resolve([]));
    await check();
    expect(getInstalledCheck()).toBe('not-installed');
    expect(canInstall()).toBe(true);
  });

  it('an error: not known, offered', async () => {
    android();
    relatedApps(() => Promise.reject(new Error('nope')));
    await check();
    expect(getInstalledCheck()).toBe('unknown');
    expect(canInstall()).toBe(true);
  });

  it('hidden on Android while the answer is pending, offered if it never comes', async () => {
    vi.useFakeTimers();
    android();
    relatedApps(() => new Promise(() => {}));
    checkInstalled();
    expect(getInstalledCheck()).toBe('pending');
    expect(canInstall()).toBe(false);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(getInstalledCheck()).toBe('unknown');
    expect(canInstall()).toBe(true);
  });

  it('asks only once', async () => {
    android();
    const ask = vi.fn(() => Promise.resolve([]));
    relatedApps(ask);
    await check();
    await check();
    expect(navigator.getInstalledRelatedApps).toHaveBeenCalledTimes(1);
  });

  it('a pending answer does not hide it on iOS (no such API there; only Android waits)', () => {
    iphone();
    relatedApps(() => new Promise(() => {}));
    checkInstalled();
    expect(canInstall()).toBe(true);
  });
});

describe('can install', () => {
  it('on a phone browser', () => {
    iphone();
    expect(canInstall()).toBe(true);
  });

  it('never on a desktop', () => {
    browser();
    expect(canInstall()).toBe(false);
  });

  it('never in the installed app', () => {
    browser({ ua: UA.androidChrome, matches: ['(display-mode: standalone)'] });
    expect(canInstall()).toBe(false);
  });
});
