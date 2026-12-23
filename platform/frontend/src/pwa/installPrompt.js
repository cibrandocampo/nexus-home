import { resetDismissalForTests } from './installDismissal';
import { bump, resetStoreForTests } from './installStore';

// Whether the app can be installed here, and Chrome's own install dialog when it offers one (ported from
// nudge's utils/installPrompt.js). The browser events can come before React renders anything, so the
// listeners are added when this module loads. Every change bumps installStore's version.
//
// Chrome fires `beforeinstallprompt` only once the page is installable and the user has tapped it and
// spent about 30 s on the site; until then the banner shows the browser menu's steps instead.

const NATIVE_PROMPT_WAIT_MS = 1500;
const INSTALLED_CHECK_MS = 1000;

let installEvent = null;
let installedThisSession = false;
// 'pending' | 'installed' | 'not-installed' | 'unknown' (navigator.getInstalledRelatedApps)
let installedCheck = 'unknown';
let checkStarted = false;

function onBeforeInstallPrompt(event) {
  event.preventDefault();
  installEvent = event;
  window.dispatchEvent(new CustomEvent('nexus:install-prompt-ready'));
  bump();
}

function onAppInstalled() {
  installedThisSession = true;
  installEvent = null;
  bump();
}

window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt);
window.addEventListener('appinstalled', onAppInstalled);

export function isStandalone() {
  if (window.matchMedia?.('(display-mode: standalone)').matches) return true;
  return window.navigator.standalone === true;
}

function isTouchMac(ua) {
  return /Macintosh/i.test(ua) && (navigator.maxTouchPoints || 0) > 1;
}

export function getPlatform() {
  const ua = navigator.userAgent || '';
  // Also Chrome, Edge and Firefox on iOS (CriOS, EdgiOS, FxiOS), whose user agents say iPhone.
  if (/iPhone|iPad|iPod/i.test(ua) || isTouchMac(ua)) return 'ios';
  if (/Android/i.test(ua) && /Firefox/i.test(ua)) return 'firefox-android';
  if (/Android/i.test(ua)) return 'android-chromium';
  return 'other';
}

export function isMobile() {
  if (navigator.userAgentData?.mobile === true) return true;
  const ua = navigator.userAgent || '';
  if (/Android|iPhone|iPod/i.test(ua) || isTouchMac(ua)) return true;
  // Large Android tablets ask for the desktop site (no "Android" in the user agent): Chrome offering to
  // install on a touch screen gives them away.
  return installEvent !== null && window.matchMedia?.('(pointer: coarse)').matches === true;
}

export function hasNativePrompt() {
  return installEvent !== null;
}

export function isInstalledThisSession() {
  return installedThisSession;
}

export function getInstalledCheck() {
  return installedCheck;
}

// Asks Chrome once whether this web app is installed (the manifest lists itself in
// `related_applications`). A missing API, an error or no answer within a second mean "not known".
export function checkInstalled() {
  if (checkStarted) return;
  checkStarted = true;
  if (typeof navigator.getInstalledRelatedApps !== 'function') return;
  installedCheck = 'pending';
  const timeout = new Promise((resolve) => setTimeout(() => resolve(null), INSTALLED_CHECK_MS));
  Promise.race([navigator.getInstalledRelatedApps(), timeout])
    .then((apps) => {
      if (apps === null) installedCheck = 'unknown';
      else installedCheck = apps.length > 0 ? 'installed' : 'not-installed';
    })
    .catch(() => {
      installedCheck = 'unknown';
    })
    .finally(bump);
}

checkInstalled();

export function canInstall() {
  if (!isMobile() || isStandalone() || installedThisSession) return false;
  if (installedCheck === 'installed') return false;
  // While Chrome on Android answers (milliseconds), stay hidden: an installed user never sees it flash.
  return !(installedCheck === 'pending' && getPlatform() === 'android-chromium');
}

// Whether the native dialog is available, waiting a moment for it where it can come: Chrome can deliver
// the event after the first tap, or again shortly after its dialog was cancelled. The tap's user
// activation outlasts the wait, so `prompt()` is still allowed. Elsewhere it never comes.
export function waitForNativePrompt(timeoutMs = NATIVE_PROMPT_WAIT_MS) {
  if (installEvent) return Promise.resolve(true);
  if (getPlatform() !== 'android-chromium' || !window.isSecureContext)
    return Promise.resolve(false);
  return new Promise((resolve) => {
    const finish = (ready) => {
      clearTimeout(timer);
      window.removeEventListener('nexus:install-prompt-ready', onReady);
      resolve(ready);
    };
    const onReady = () => finish(true);
    const timer = setTimeout(() => finish(false), timeoutMs);
    window.addEventListener('nexus:install-prompt-ready', onReady);
  });
}

export async function triggerNativePrompt() {
  if (!installEvent) throw new Error('No captured beforeinstallprompt event to trigger.');
  const event = installEvent;
  installEvent = null;
  bump();
  await event.prompt();
  return event.userChoice;
}

export function resetInstallForTests() {
  installEvent = null;
  installedThisSession = false;
  installedCheck = 'unknown';
  checkStarted = false;
  resetDismissalForTests();
  resetStoreForTests();
}
