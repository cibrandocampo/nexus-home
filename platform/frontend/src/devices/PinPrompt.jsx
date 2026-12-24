import { Anchor, Button, Group, Loader, Stack, Text } from '@mantine/core';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useAuth } from '../auth/useAuth';
import { PinField } from '../components/PinField';
import { DeviceErrorAlert } from './DeviceErrorAlert';
import { PinSetup } from './PinSetup';

// The content of the dialog that opens the door: the PIN in place of "are you sure?". `opening` is the
// command's mutation and `send(pin)` its call; only the user's typing sends it, never a retry.
export function PinPrompt({ opening, send, onClose }) {
  const { t } = useTranslation();
  const { user, markPin } = useAuth();
  const [changing, setChanging] = useState(false);
  const [saved, setSaved] = useState(false);
  const [value, setValue] = useState('');
  const [left, setLeft] = useState(null);
  const [error, setError] = useState(null);
  const field = useRef(null);
  const sending = useRef(false); // at once, unlike `isPending`: two keys can come before a render

  const typed = (pin) => {
    if (sending.current) return;
    sending.current = true;
    setSaved(false);
    setLeft(null);
    setError(null);
    send(pin, {
      onSuccess: onClose,
      onError: (failure) => {
        sending.current = false;
        setValue('');
        field.current?.focus();
        // The platform knows better than this browser: the PIN may have changed on another device.
        if (failure.code === 'pin_not_set') markPin('none');
        else if (failure.code === 'pin_blocked') markPin('blocked');
        else if (failure.code === 'pin_wrong') setLeft(failure.extra.attempts_left);
        else setError(failure);
      },
    });
  };

  if (changing || user.pin !== 'set')
    return (
      <PinSetup
        onCancel={onClose}
        onDone={() => {
          setChanging(false);
          setSaved(true);
          setLeft(null);
        }}
      />
    );
  return (
    <Stack>
      <Text role="status">{t(saved ? 'pin.askSaved' : 'pin.ask')}</Text>
      <PinField
        label={t('pin.label')}
        ref={field}
        value={value}
        onChange={setValue}
        onFull={typed}
        busy={opening.isPending}
        rightSection={opening.isPending && <Loader size="xs" aria-label={t('common.loading')} />}
        error={left !== null && t('pin.wrong', { count: left })}
      />
      {/* The focus stays in the field, ready to type again: the alert is announced by itself. */}
      <DeviceErrorAlert
        error={error}
        focused={false}
        messages={{ connection_problem: t('pin.mayBeMoving') }}
      />
      <Group justify="space-between">
        <Anchor
          component="button"
          type="button"
          size="sm"
          disabled={opening.isPending}
          onClick={() => setChanging(true)}
        >
          {t('pin.forgot')}
        </Anchor>
        <Button variant="default" onClick={onClose} disabled={opening.isPending}>
          {t('common.cancel')}
        </Button>
      </Group>
    </Stack>
  );
}
