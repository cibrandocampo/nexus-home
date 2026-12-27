import { expect, test } from '@playwright/test';

import { setAccess, signInAtNas, uniqueEmail } from '../helpers';

// The trip starts and ends under /api: the service worker must let those page loads through, never
// answer them with the cached app.
test('with the service worker in control, the trip to the NAS goes and comes back', async ({
  page,
}) => {
  await setAccess({ sso: 'signup_access' });
  try {
    await page.goto('/login');
    await page.evaluate(() => navigator.serviceWorker.ready);
    await page.reload();
    await expect
      .poll(() => page.evaluate(() => navigator.serviceWorker.controller !== null))
      .toBe(true);

    const email = uniqueEmail('nas-pwa');
    await signInAtNas(page, { username: email.split('@')[0], email });

    await expect(page.getByRole('heading', { name: 'Welcome!' })).toBeVisible();
  } finally {
    await setAccess({ sso: 'signup' });
  }
});
