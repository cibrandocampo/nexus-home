// Looks for a new release of the app. A browser checks the worker on every page load, but an installed
// app brought back from the background does not load a page: ask when it becomes visible again and every
// hour while it stays open. The platform may be unreachable then: a failed check is ignored (the next
// one tries again). With registerType 'autoUpdate', a new worker found here reloads the open app.
export const UPDATE_EVERY_MS = 60 * 60 * 1000;

export function watchForUpdates(registration, { intervalMs = UPDATE_EVERY_MS } = {}) {
  if (!registration) return () => {};

  const check = () => {
    registration.update().catch(() => {});
  };
  const onVisibility = () => {
    if (document.visibilityState === 'visible') check();
  };

  document.addEventListener('visibilitychange', onVisibility);
  const timer = setInterval(check, intervalMs);
  return () => {
    document.removeEventListener('visibilitychange', onVisibility);
    clearInterval(timer);
  };
}
