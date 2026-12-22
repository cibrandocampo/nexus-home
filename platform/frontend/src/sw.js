// The app's service worker (vite-plugin-pwa, injectManifest; docs/plans/pwa.md). It precaches the built
// app (HTML, JS, CSS, icons) and nothing else: no device state ever comes from a cache, and /api always
// goes to the network. The future push notifications add their `push` and `notificationclick` handlers
// to this file.
import { clientsClaim } from 'workbox-core';
import { cleanupOutdatedCaches, matchPrecache, precacheAndRoute } from 'workbox-precaching';
import { NavigationRoute, registerRoute } from 'workbox-routing';
import { NetworkOnly } from 'workbox-strategies';

import { navigationPlugins } from './pwa/navigationPlugins';

// A new release takes over at once (the open app then reloads: registerType 'autoUpdate'); without
// these it would wait until every window of the app is closed.
self.skipWaiting();
clientsClaim();

cleanupOutdatedCaches();
// directoryIndex null: the precache does not answer "/" itself, page loads go through the route below.
precacheAndRoute(self.__WB_MANIFEST, { directoryIndex: null });

// Page loads: the server's index.html (a new release is seen at once), or the precached one when the
// network fails, takes over 3 s or the proxy answers 502/503/504. Nothing is cached at run time.
registerRoute(
  new NavigationRoute(
    new NetworkOnly({ networkTimeoutSeconds: 3, plugins: navigationPlugins(matchPrecache) }),
    { denylist: [/^\/api\//] },
  ),
);
