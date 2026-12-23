import { Download, X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';

import { useInstallAction } from '../pwa/useInstallAction';
import { useInstallPrompt } from '../pwa/useInstallPrompt';
import classes from './InstallBanner.module.css';
import { InstallSheet } from './InstallSheet';

// Offers to install the app on a phone or tablet browser (docs/plans/install-banner.md): nudge's install
// notice, a navy tile with the amber action (the one place besides the logo where amber is an action).
// Install opens Chrome's own dialog when it offers one, otherwise the steps for this browser; "Not now"
// hides it on this device for a week. Inside the app it sticks under the header (`sticky`); on the screens
// before the app it sits still below the brand.
export function InstallBanner({ sticky = false }) {
  const { t } = useTranslation();
  const { canInstall, dismissed, dismiss, platform } = useInstallPrompt();
  const { install, sheetOpen, closeSheet } = useInstallAction();
  const shown = canInstall && !dismissed;

  return (
    <>
      {shown && <Banner sticky={sticky} onInstall={install} onClose={dismiss} t={t} />}
      <InstallSheet platform={platform} opened={sheetOpen} onClose={closeSheet} />
    </>
  );
}

function Banner({ sticky, onInstall, onClose, t }) {
  const ref = useRef(null);

  // Inside the app the banner covers the top of the page while it sticks: its height (it wraps on a
  // narrow phone) goes to `--install-banner-h`, which base.css adds to the scroll padding.
  useEffect(() => {
    if (!sticky) return undefined;
    const root = document.documentElement;
    const write = () =>
      root.style.setProperty('--install-banner-h', `${Math.ceil(ref.current.offsetHeight)}px`);
    write();
    const observer = new ResizeObserver(write);
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      root.style.removeProperty('--install-banner-h');
    };
  }, [sticky]);

  const close = () => {
    onClose();
    // The focused button goes away with the banner: the page itself takes the focus.
    document.querySelector('main')?.focus();
  };

  return (
    <div
      ref={ref}
      className={sticky ? `${classes.slot} ${classes.sticky}` : classes.slot}
      data-install-banner=""
      {...(sticky ? { 'data-install-banner-sticky': '' } : {})}
    >
      <section className={classes.banner} aria-label={t('install.region')}>
        <Download className={classes.icon} aria-hidden />
        <span className={classes.text}>
          <span className={classes.title}>{t('install.title')}</span>
          <span className={classes.detail}>{t('install.detail')}</span>
        </span>
        <button type="button" className={classes.cta} onClick={onInstall}>
          {t('install.cta')}
        </button>
        <button
          type="button"
          className={classes.close}
          onClick={close}
          aria-label={t('install.close')}
        >
          <X size={20} aria-hidden />
        </button>
      </section>
    </div>
  );
}
