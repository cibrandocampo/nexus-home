import { useSyncExternalStore } from 'react';

import { dismiss, isDismissed } from './installDismissal';
import { canInstall, getPlatform, hasNativePrompt } from './installPrompt';
import { getVersion, subscribe } from './installStore';

// What the install banner needs, re-read whenever the install state changes (the store's version is the
// snapshot: a primitive, so React compares it cheaply; the values are derived at render). `canInstall`
// does not include the dismissal: `dismissed` is separate and the banner combines them.
export function useInstallPrompt() {
  useSyncExternalStore(subscribe, getVersion);
  return {
    canInstall: canInstall(),
    platform: getPlatform(),
    hasNativePrompt: hasNativePrompt(),
    dismissed: isDismissed(),
    dismiss,
  };
}
