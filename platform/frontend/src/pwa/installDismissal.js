import { bump } from './installStore';

// "Not now" on the install banner: hidden on this device for a week, then offered again until the app
// is installed. A storage that cannot be read counts as not dismissed; one that cannot be written still
// hides the banner for this page's life (the flag lives here, so it survives the banner remounting when
// sign-in swaps the layouts).
export const DISMISS_DAYS = 7;
export const DISMISS_KEY = 'nexus-install-dismissed-at';
const DISMISS_MS = DISMISS_DAYS * 24 * 60 * 60 * 1000;

let dismissedThisPage = false;

export function isDismissed(now = Date.now()) {
  if (dismissedThisPage) return true;
  let stored;
  try {
    stored = Number(localStorage.getItem(DISMISS_KEY));
  } catch {
    return false;
  }
  return Number.isFinite(stored) && stored > 0 && now - stored < DISMISS_MS;
}

export function dismiss(now = Date.now()) {
  try {
    localStorage.setItem(DISMISS_KEY, String(now));
  } catch {
    dismissedThisPage = true;
  }
  bump();
}

export function resetDismissalForTests() {
  dismissedThisPage = false;
}
