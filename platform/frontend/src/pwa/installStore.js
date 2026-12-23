// One notifier for everything the install banner reads (installPrompt.js, installDismissal.js): a
// version number that each change bumps, so `useSyncExternalStore` gets a primitive snapshot.
const listeners = new Set();
let version = 0;

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getVersion() {
  return version;
}

export function bump() {
  version += 1;
  for (const listener of listeners) listener();
}

export function resetStoreForTests() {
  version = 0;
}
