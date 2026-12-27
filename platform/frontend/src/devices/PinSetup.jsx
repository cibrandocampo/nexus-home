import { Button, Group, PasswordInput, Stack, Text, TextInput } from '@mantine/core';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useAuth } from '../auth/useAuth';
import { PinField } from '../components/PinField';
import { DeviceErrorAlert } from './DeviceErrorAlert';

const ERRORS = ['invalid_credentials', 'locked', 'email_not_configured', 'method_mismatch'];
// For the proof's fields: they always come from something done inside the open dialog.
const takeFocus = (node) => node?.focus();

// What this account signs in with, asked last: it travels with the new PIN, so a wrong one is
// explained here and the PIN is not typed again.
function Proof({ busy, error, onSend, onSave, onCancel }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [secret, setSecret] = useState('');
  const [sent, setSent] = useState(false);
  const byCode = user.auth_method !== 'password'; // with SSO too: the NAS is not asked again

  const submit = (event) => {
    event.preventDefault();
    const value = secret.trim();
    if (value && !busy) onSave(byCode ? { code: value } : { password: secret });
  };
  const send = async () => {
    if (await onSend()) setSent(true);
  };

  return (
    <form onSubmit={submit} noValidate>
      <Stack>
        <Text role="status">
          {byCode
            ? t(sent ? 'pin.proof.codeSent' : 'pin.proof.code', { email: user.email })
            : t('pin.proof.password')}
        </Text>
        {!byCode && (
          <PasswordInput
            label={t('pin.proof.passwordLabel')}
            autoComplete="current-password"
            ref={takeFocus}
            value={secret}
            onChange={(event) => setSecret(event.currentTarget.value)}
          />
        )}
        {byCode && sent && (
          <TextInput
            label={t('pin.proof.codeLabel')}
            size="md"
            inputMode="numeric"
            autoComplete="one-time-code"
            ref={takeFocus}
            value={secret}
            onChange={(event) =>
              setSecret(event.currentTarget.value.replace(/\D/g, '').slice(0, 6))
            }
          />
        )}
        {error}
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
          {byCode && (
            <Button
              ref={takeFocus}
              variant={sent ? 'default' : 'filled'}
              onClick={send}
              loading={busy && !sent}
            >
              {t(sent ? 'pin.proof.sendAgain' : 'pin.proof.send')}
            </Button>
          )}
          {(!byCode || sent) && (
            <Button type="submit" loading={busy}>
              {t('pin.save')}
            </Button>
          )}
        </Group>
      </Stack>
    </form>
  );
}

// Creating the PIN (typed twice), or changing it (typed twice, then the proof). In a dialog, from the
// door or from the profile.
export function PinSetup({ onDone, onCancel }) {
  const { t } = useTranslation();
  const { user, savePin, sendPinCode } = useAuth();
  const [before] = useState(user.pin); // `savePin` changes it while this is still on screen
  const [needsProof, setNeedsProof] = useState(before !== 'none');
  const [step, setStep] = useState('new'); // new | repeat | proof
  const [first, setFirst] = useState('');
  const [value, setValue] = useState('');
  const [different, setDifferent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const field = useRef(null);

  const run = async (action) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (failure) {
      if (failure.code === 'proof_required') {
        // Created meanwhile on another device: this is a change.
        setNeedsProof(true);
        setStep('proof');
      } else setError(failure);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const save = async (pin, proof) => {
    if (await run(() => savePin({ pin, ...proof }))) onDone();
  };

  const typed = async (pin) => {
    setDifferent(false);
    setError(null);
    if (step === 'new') {
      setFirst(pin);
      setValue('');
      setStep('repeat');
    } else if (pin !== first) {
      setValue('');
      setDifferent(true);
      setStep('new');
    } else if (needsProof) setStep('proof');
    else {
      await save(pin);
      setValue('');
      setStep((now) => (now === 'proof' ? now : 'new'));
      field.current?.focus();
    }
  };

  const messages = Object.fromEntries(ERRORS.map((code) => [code, t(`pin.errors.${code}`)]));
  // The usual advice, a password for the account, is not possible with SSO.
  if (user.auth_method === 'sso')
    messages.email_not_configured = t('login.errors.email_not_configured');
  const alert = <DeviceErrorAlert error={error} messages={messages} />;

  if (step === 'proof')
    return (
      <Proof
        busy={busy}
        error={alert}
        onSend={() => run(sendPinCode)}
        onSave={(proof) => save(first, proof)}
        onCancel={onCancel}
      />
    );
  return (
    <Stack>
      <Text>{t(`pin.intro.${before}`)}</Text>
      {/* The same field for both: the focus and the number pad stay. The status says it moved on. */}
      <Text role="status" fw={500}>
        {t(step === 'new' ? 'pin.choose' : 'pin.repeat')}
      </Text>
      <PinField
        aria-label={t(step === 'new' ? 'pin.new' : 'pin.newAgain')}
        ref={field}
        value={value}
        onChange={setValue}
        onFull={typed}
        busy={busy}
        error={different && t('pin.different')}
      />
      {alert}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
      </Group>
    </Stack>
  );
}
