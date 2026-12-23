import { vi } from 'vitest';

// Browsers for the install banner's tests: a user agent, optional UA-CH, touch points and the media
// queries that match. Restored by `vi.restoreAllMocks()` (setup.js resets the install state itself).
export const UA = {
  androidChrome:
    'Mozilla/5.0 (Linux; Android 15; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Mobile Safari/537.36',
  androidFirefox: 'Mozilla/5.0 (Android 15; Mobile; rv:140.0) Gecko/140.0 Firefox/140.0',
  iphoneSafari:
    'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1',
  iphoneChrome:
    'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/141.0 Mobile/15E148 Safari/604.1',
  ipad: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Safari/605.1.15',
  desktopChrome:
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36',
};

export function browser({ ua = UA.desktopChrome, touchPoints = 0, mobileHint, matches = [] } = {}) {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(ua);
  Object.defineProperty(navigator, 'maxTouchPoints', { configurable: true, value: touchPoints });
  Object.defineProperty(navigator, 'userAgentData', {
    configurable: true,
    value: mobileHint === undefined ? undefined : { mobile: mobileHint },
  });
  vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({
    matches: matches.includes(query),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

export const android = () => browser({ ua: UA.androidChrome, touchPoints: 5 });
export const iphone = () => browser({ ua: UA.iphoneSafari, touchPoints: 5 });

// A beforeinstallprompt as Chrome sends it: `prompt()` recorded, the user's choice already known.
export function fireInstallPrompt(outcome = 'accepted') {
  const event = new Event('beforeinstallprompt', { cancelable: true });
  event.prompt = vi.fn().mockResolvedValue(undefined);
  event.userChoice = Promise.resolve({ outcome });
  window.dispatchEvent(event);
  return event;
}

export function relatedApps(answer) {
  Object.defineProperty(navigator, 'getInstalledRelatedApps', {
    configurable: true,
    value: answer === undefined ? undefined : vi.fn(answer),
  });
}
