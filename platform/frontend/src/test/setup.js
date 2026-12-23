import '@testing-library/jest-dom/vitest';

import { notifications } from '@mantine/notifications';
import { cleanup, configure } from '@testing-library/react';
import { afterAll, afterEach, beforeAll } from 'vitest';

import { setAccessToken } from '../api/client';
import { resetConnectionForTests } from '../api/connection';
import { resetInstallForTests } from '../pwa/installPrompt';
import i18n from '../i18n';
import { server } from './server';

// The first render of a file (Mantine, coverage instrumentation, a loaded container) can take more
// than the default 1 s that findBy/waitFor wait; several suites on one machine, much more.
configure({ asyncUtilTimeout: 10_000 }); // within the 15 s each test has (vite.config.js)

// jsdom lacks APIs Mantine uses.
window.matchMedia ??= (query) => ({
  matches: false,
  media: query,
  onchange: null,
  addEventListener: () => {},
  removeEventListener: () => {},
  addListener: () => {},
  removeListener: () => {},
  dispatchEvent: () => false,
});
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Element.prototype.scrollIntoView ??= () => {};
// jsdom has the <dialog> element but not its methods (the connection layer): open and close only.
// The top layer, inertness and focus containment are a browser's, checked end to end.
HTMLDialogElement.prototype.showModal ??= function showModal() {
  this.setAttribute('open', '');
};
HTMLDialogElement.prototype.close ??= function close() {
  if (!this.hasAttribute('open')) return;
  this.removeAttribute('open');
  this.dispatchEvent(new Event('close'));
};
// Web Animations (BottomNav's sliding pill).
Element.prototype.getAnimations ??= () => [];
Element.prototype.animate ??= () => ({ cancel() {}, finish() {} });

// A React update outside act() means a test ended (or asserted) while the page was still changing:
// it fails the test instead of only printing a warning. Wait for what the user would see
// (findBy*, Testing Library's waitFor; vi.waitFor is not act-aware).
const actWarnings = [];
const consoleError = console.error;
console.error = (...args) => {
  if (typeof args[0] === 'string' && args[0].includes('not wrapped in act')) {
    actWarnings.push(args[0].split('\n')[0]);
  }
  consoleError(...args);
};

beforeAll(async () => {
  server.listen({ onUnhandledRequest: 'error' });
  // Lazy pages (App.jsx): import them once up front so a test's first render does not wait for the
  // module to be transformed.
  await Promise.all([import('../pages/ProfilePage'), import('../pages/UsersPage')]);
});
afterEach(async () => {
  cleanup();
  // Notifications live in a module-level store that outlives each render.
  notifications.clean();
  server.resetHandlers();
  setAccessToken(null);
  // The connection store is module-level: each test starts with the platform reachable, no check
  // running and no recovery callback left from an earlier render.
  resetConnectionForTests();
  // The install state (pwa/installPrompt.js, installDismissal.js) is module-level too.
  resetInstallForTests();
  localStorage.clear();
  await i18n.changeLanguage('en');
  failOnActWarnings();
});
afterAll(() => {
  server.close();
  // Warnings after the last test of a file (between tests they fail the next one).
  failOnActWarnings();
});

function failOnActWarnings() {
  if (actWarnings.length) {
    const found = actWarnings.splice(0);
    throw new Error(`React updates outside act():\n${found.join('\n')}`);
  }
}
