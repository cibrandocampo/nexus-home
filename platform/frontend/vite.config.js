import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { VitePWA } from 'vite-plugin-pwa';

// Installable app (docs/plans/pwa.md): our own worker (src/sw.js, injectManifest) precaches the built
// app only; /api is never cached. A new release activates at once and reloads open pages (autoUpdate);
// main.jsx registers it (no inline script: the CSP keeps script-src 'self'). Off in the dev server.
const pwa = VitePWA({
  strategies: 'injectManifest',
  srcDir: 'src',
  filename: 'sw.js',
  registerType: 'autoUpdate',
  injectRegister: false,
  devOptions: { enabled: false },
  injectManifest: { globPatterns: ['**/*.{js,css,html,png,ico,svg}'] },
  // The glob already precaches the manifest's icons: do not list them a second time.
  includeManifestIcons: false,
  manifest: {
    id: '/',
    name: 'nexusHome',
    short_name: 'nexusHome',
    start_url: '/',
    scope: '/',
    display: 'standalone',
    // The app itself: Chrome on Android tells the install banner when it is already installed
    // (navigator.getInstalledRelatedApps).
    related_applications: [{ platform: 'webapp', url: '/manifest.webmanifest' }],
    // The light page colour (theme.js, boot.css): a manifest has no dark variant.
    theme_color: '#fafafa',
    background_color: '#fafafa',
    icons: [
      { src: '/icons/pwa-64x64.png', sizes: '64x64', type: 'image/png' },
      { src: '/icons/pwa-192x192.png', sizes: '192x192', type: 'image/png' },
      { src: '/icons/pwa-512x512.png', sizes: '512x512', type: 'image/png' },
      {
        src: '/icons/maskable-icon-512x512.png',
        sizes: '512x512',
        type: 'image/png',
        purpose: 'maskable',
      },
    ],
  },
});

export default defineConfig({
  plugins: [react(), pwa],
  server: {
    port: 5173,
    // In the dev stack the API runs in the backend container; the browser only talks to Vite.
    proxy: { '/api': { target: process.env.API_TARGET ?? 'http://localhost:8000' } },
  },
  build: {
    rollupOptions: {
      output: {
        // Libraries change less often than the app: their own chunks stay cached across releases.
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined;
          if (id.includes('@mantine')) return 'mantine';
          if (/[\\/]node_modules[\\/](react|react-dom|react-router|scheduler)[\\/]/.test(id)) {
            return 'react';
          }
          return 'vendor';
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.js'],
    css: false,
    // Page tests render the whole app (router, Mantine, MSW): 5 s is too tight on a busy machine
    // (several suites at once, CI runners). A real hang still fails, three times later.
    testTimeout: 15_000,
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{js,jsx}'],
      // main.jsx and the service worker cannot run under jsdom; their logic lives in tested modules.
      exclude: ['src/main.jsx', 'src/sw.js', 'src/test/**', 'src/**/*.test.{js,jsx}'],
      thresholds: { statements: 95, branches: 90, functions: 95, lines: 95 },
    },
  },
});
