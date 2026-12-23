import { devices, expect, test } from '@playwright/test';

import { loginAsAdmin } from '../helpers.js';

// The install banner on a phone browser (docs/plans/install-banner.md). Phones are emulated on this
// project's Chromium (its secure-origin flag makes Chrome's install APIs available): the device descriptors
// lose `defaultBrowserType`, since an iPhone descriptor would ask for WebKit.

function phone(name) {
  const { defaultBrowserType: _browser, ...descriptor } = devices[name];
  return descriptor;
}

const ANDROID = phone('Pixel 7');
const IPHONE = phone('iPhone 15');

async function open(browser, baseURL, device, { init, viewport } = {}) {
  const context = await browser.newContext({
    ...device,
    ...(viewport ? { viewport } : {}),
    baseURL,
    locale: 'en-GB',
  });
  for (const script of init ?? []) await context.addInitScript(script);
  const page = await context.newPage();
  return { context, page };
}

const banner = (page) => page.getByRole('region', { name: 'Install the app' });

// Chrome's beforeinstallprompt, sent once the page has loaded: `prompt()` is recorded on window.
function chromeOffersInstall() {
  window.addEventListener('load', () => {
    window.__prompted = 0;
    const event = new Event('beforeinstallprompt', { cancelable: true });
    event.prompt = async () => {
      window.__prompted += 1;
    };
    event.userChoice = Promise.resolve({ outcome: 'accepted', platform: 'web' });
    window.dispatchEvent(event);
  });
}

test.describe('install banner', () => {
  test("Android: Install opens Chrome's dialog once Chrome offers it", async ({
    browser,
    baseURL,
  }) => {
    const { context, page } = await open(browser, baseURL, ANDROID, {
      init: [chromeOffersInstall],
    });
    await page.goto('/login');
    await expect(banner(page)).toBeVisible();
    await page.waitForFunction(() => window.__prompted === 0);
    await banner(page).getByRole('button', { name: 'Install', exact: true }).click();
    await expect.poll(() => page.evaluate(() => window.__prompted)).toBe(1);
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await context.close();
  });

  test('Android before Chrome offers it: Install shows the browser menu steps', async ({
    browser,
    baseURL,
  }) => {
    const { context, page } = await open(browser, baseURL, ANDROID);
    await page.goto('/login');
    await banner(page).getByRole('button', { name: 'Install', exact: true }).click();
    const sheet = page.getByRole('dialog', { name: 'Install nexusHome' });
    await expect(sheet).toBeVisible({ timeout: 5000 });
    await expect(sheet.getByRole('listitem')).toHaveCount(3);
    await context.close();
  });

  test('iPhone: Install shows the Share steps, Esc closes them', async ({ browser, baseURL }) => {
    const { context, page } = await open(browser, baseURL, IPHONE);
    await page.goto('/login');
    await banner(page).getByRole('button', { name: 'Install', exact: true }).click();
    const sheet = page.getByRole('dialog', { name: 'Add nexusHome to your home screen' });
    await expect(sheet).toBeVisible();
    await expect(sheet.getByRole('listitem')).toHaveText([
      /Tap Share/,
      /Tap Add to Home Screen/,
      /Keep Open as Web App on/,
    ]);
    await page.keyboard.press('Escape');
    await expect(sheet).toBeHidden();
    await context.close();
  });

  test('"Not now" hides it, still hidden after a reload', async ({ browser, baseURL }) => {
    const { context, page } = await open(browser, baseURL, IPHONE);
    await page.goto('/login');
    await banner(page).getByRole('button', { name: 'Not now' }).click();
    await expect(banner(page)).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Sign in or create an account' })).toBeVisible();
    await expect(banner(page)).toHaveCount(0);
    await context.close();
  });

  test('not in the installed app', async ({ browser, baseURL }) => {
    const { context, page } = await open(browser, baseURL, ANDROID, {
      init: [
        () => {
          const original = window.matchMedia.bind(window);
          window.matchMedia = (query) =>
            query === '(display-mode: standalone)'
              ? { matches: true, media: query, addEventListener() {}, removeEventListener() {} }
              : original(query);
        },
      ],
    });
    await page.goto('/login');
    await expect(page.getByRole('heading', { name: 'Sign in or create an account' })).toBeVisible();
    await expect(banner(page)).toHaveCount(0);
    await context.close();
  });

  test('not when Chrome says the app is installed, not even for a moment', async ({
    browser,
    baseURL,
  }) => {
    const { context, page } = await open(browser, baseURL, ANDROID, {
      init: [
        () => {
          Object.defineProperty(navigator, 'getInstalledRelatedApps', {
            configurable: true,
            value: () => Promise.resolve([{ platform: 'webapp' }]),
          });
          window.__bannerSeen = false;
          new MutationObserver(() => {
            if (document.querySelector('[data-install-banner]')) window.__bannerSeen = true;
          }).observe(document, { childList: true, subtree: true });
        },
      ],
    });
    await page.goto('/login');
    await expect(page.getByRole('heading', { name: 'Sign in or create an account' })).toBeVisible();
    await page.waitForTimeout(2000);
    expect(await page.evaluate(() => window.__bannerSeen)).toBe(false);
    await context.close();
  });

  test('not on a computer', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByRole('heading', { name: 'Sign in or create an account' })).toBeVisible();
    await expect(banner(page)).toHaveCount(0);
  });

  test('inside the app it stays under the header while the page scrolls', async ({
    browser,
    baseURL,
  }) => {
    const { context, page } = await open(browser, baseURL, ANDROID, {
      viewport: { width: 412, height: 480 },
    });
    await loginAsAdmin(page);
    await expect(banner(page)).toBeVisible();
    // Make sure the page is taller than the screen, whatever the overview holds.
    await page.evaluate(() => {
      const filler = document.createElement('div');
      filler.style.height = '2000px';
      document.querySelector('main').append(filler);
    });
    await page.mouse.wheel(0, 600);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    const { bannerTop, headerBottom } = await page.evaluate(() => ({
      bannerTop: document.querySelector('[data-install-banner-sticky]').getBoundingClientRect().top,
      headerBottom: document.querySelector('header').getBoundingClientRect().bottom,
    }));
    expect(Math.round(bannerTop)).toBe(Math.round(headerBottom));
    await context.close();
  });
});
