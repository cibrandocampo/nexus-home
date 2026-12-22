import { Loader, Stack, Text, Title } from '@mantine/core';
import { useEffect, useId, useRef } from 'react';
import { useTranslation } from 'react-i18next';

import { getConnection, useConnection } from '../api/connection';
import classes from './ConnectionLayer.module.css';
import { Logo } from './Logo';

// `inert` stops clicks and focus, not keys heard on `window`: Mantine's modals close on an Esc there, which
// would lose what was typed in them. While the platform is down no key reaches the app (stopping
// propagation keeps the browser's own handling, such as the refused `cancel`). Added when this module
// loads, before any modal: Mantine also listens on `window` in the capture phase, and listeners on one
// target and phase run in the order they were added.
for (const type of ['keydown', 'keyup', 'keypress']) {
  window.addEventListener(
    type,
    (event) => {
      if (getConnection() === 'down') event.stopImmediatePropagation();
    },
    true,
  );
}

// While the platform cannot be reached (api/connection.js), a grey layer covers the whole app with a
// clear message, and nothing underneath can be used. A native modal <dialog>: the browser puts it in
// the top layer (above Mantine's modals, menus and toasts, whatever their z-index), makes the rest of
// the page inert and keeps focus inside. The page underneath stays mounted: typed input, forms, the
// sign-in step and an open modal are all there when the platform answers again, and the layer goes.
// It cannot be dismissed: Esc and the back gesture are refused while the platform is down. Its content
// is always rendered (hidden while closed), so the names it is labelled by always exist.
export function ConnectionLayer() {
  const { t } = useTranslation();
  const down = useConnection() === 'down';
  const ref = useRef(null);
  const titleId = useId();
  const hintId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (down && !dialog.open) dialog.showModal();
    if (!down && dialog.open) dialog.close();
  }, [down]);

  useEffect(() => {
    const dialog = ref.current;
    const refuse = (event) => event.preventDefault();
    // A browser may still close it after repeated close requests: open it again while down.
    const reopen = () => {
      if (dialog.dataset.down === 'true' && !dialog.open) dialog.showModal();
    };
    dialog.addEventListener('cancel', refuse);
    dialog.addEventListener('close', reopen);
    return () => {
      dialog.removeEventListener('cancel', refuse);
      dialog.removeEventListener('close', reopen);
    };
  }, []);

  return (
    <dialog
      ref={ref}
      className={classes.layer}
      aria-labelledby={titleId}
      aria-describedby={hintId}
      data-down={down}
      closedby="none"
    >
      <Stack align="center" gap="sm" className={classes.content}>
        <Logo size={56} />
        <Title order={1} id={titleId} className={classes.title}>
          {t('connection.title')}
        </Title>
        <Text id={hintId} ta="center" c="dimmed">
          {t('connection.hint')}
        </Text>
        <Stack align="center" gap={6} mt="xs" role="status">
          <Loader size="sm" aria-hidden="true" />
          <Text size="sm" c="dimmed">
            {t('connection.retrying')}
          </Text>
        </Stack>
      </Stack>
    </dialog>
  );
}
