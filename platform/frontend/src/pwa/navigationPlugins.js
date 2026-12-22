// Workbox plugins of the service worker's navigation route (src/sw.js), kept apart so they run under
// Vitest. Page loads go to the network; when it fails, hangs (the strategy's timeout) or the reverse
// proxy reports the app down (502/503/504, its own error page), the precached app shell answers, so the
// app starts and shows its own connection layer instead of the proxy's or the browser's error page.
const PROXY_DOWN = new Set([502, 503, 504]);

export function navigationPlugins(matchPrecache) {
  return [
    {
      fetchDidSucceed: async ({ response }) => {
        if (PROXY_DOWN.has(response.status)) {
          throw new Error(`navigation answered ${response.status}`);
        }
        return response;
      },
      handlerDidError: async () => matchPrecache('/index.html'),
    },
  ];
}
