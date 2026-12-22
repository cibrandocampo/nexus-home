import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import './styles/base.css';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { registerSW } from 'virtual:pwa-register';

import App from './App';
import { watchForUpdates } from './pwa/updates';

// The service worker (src/sw.js): a new release reloads the open app as soon as it activates.
// Only this file imports the plugin's virtual module, so the tests never load it.
registerSW({
  immediate: true,
  onRegisteredSW: (_url, registration) => watchForUpdates(registration),
});

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
