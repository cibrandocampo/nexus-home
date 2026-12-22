// Whether the platform can be reached (docs/plans/pwa.md, "Connection problem"). A failed or slow
// request never decides by itself: it asks for a check, and GET /api/health decides. While the
// platform is down the app shows its connection layer and asks again every 2 s; every check that ends
// ok runs the recovery callbacks (the query client reloads what failed).
import { useSyncExternalStore } from 'react';

export const HEALTH_TIMEOUT_MS = 3000;
export const RETRY_MS = 2000;

let state = 'ok'; // ok | down
let checking = null; // the running check's promise ('ok' | 'down')
let retryTimer = null;
let generation = 0; // a reset for tests drops the results of checks started before it
const listeners = new Set();
const okCallbacks = new Set();

export const getConnection = () => state;

export function subscribeConnection(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useConnection() {
  return useSyncExternalStore(subscribeConnection, getConnection);
}

// Runs after every check that finds the platform reachable, with whether it was down before.
export function onCheckOk(callback) {
  okCallbacks.add(callback);
  return () => okCallbacks.delete(callback);
}

function setState(next) {
  if (state === next) return;
  state = next;
  listeners.forEach((listener) => listener());
}

// The health request goes straight to fetch, never through the API client: its failure is the answer,
// not a new suspicion.
async function healthAnswersOk() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS);
  try {
    const response = await fetch('/api/health', {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: controller.signal,
    });
    return response.status === 200;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

async function check() {
  const started = generation;
  const wasDown = state === 'down';
  const ok = await healthAnswersOk();
  if (started !== generation) return state;
  if (ok) {
    setState('ok');
    okCallbacks.forEach((callback) => callback({ wasDown }));
    return 'ok';
  }
  setState('down');
  retryTimer = setTimeout(() => {
    retryTimer = null;
    suspect();
  }, RETRY_MS);
  return 'down';
}

// Something looks wrong (a request failed, hung or the browser went offline): check once. Callers
// during a running check share it; the promise gives its result.
export function suspect() {
  if (!checking) {
    clearTimeout(retryTimer);
    retryTimer = null;
    const run = check().finally(() => {
      if (checking === run) checking = null;
    });
    checking = run;
  }
  return checking;
}

// While down, look again as soon as the network or the app comes back.
function lookAgainIfDown() {
  if (state === 'down') suspect();
}

if (typeof window !== 'undefined') {
  window.addEventListener('offline', () => suspect());
  window.addEventListener('online', lookAgainIfDown);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') lookAgainIfDown();
  });
}

export function resetConnectionForTests() {
  generation += 1;
  clearTimeout(retryTimer);
  retryTimer = null;
  checking = null;
  okCallbacks.clear();
  setState('ok');
}
