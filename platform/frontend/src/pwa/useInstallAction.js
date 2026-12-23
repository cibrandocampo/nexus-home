import { useRef, useState } from 'react';

import { triggerNativePrompt, waitForNativePrompt } from './installPrompt';

// What tapping Install does: the browser's own dialog when it offers one, otherwise the steps sheet. A
// second tap while the first is in progress is ignored, or it would find the prompt used and open the
// sheet over the dialog.
export function useInstallAction() {
  const [sheetOpen, setSheetOpen] = useState(false);
  const inProgress = useRef(false);

  const install = async () => {
    if (inProgress.current) return;
    inProgress.current = true;
    try {
      if (await waitForNativePrompt()) {
        await triggerNativePrompt();
        return;
      }
    } catch {
      // The captured event was already used: the steps still work.
    } finally {
      inProgress.current = false;
    }
    setSheetOpen(true);
  };

  return { install, sheetOpen, closeSheet: () => setSheetOpen(false) };
}
