import { Anchor, Checkbox, Loader, Stack, Text, Title } from '@mantine/core';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { isConnectionProblem } from '../api/client';
import { DeviceErrorAlert } from '../devices/DeviceErrorAlert';
import { Section } from '../devices/Section';
import { useAccess, useUpdateAccess } from './admin/accessApi';
import { ConfirmDialog } from './admin/ConfirmDialog';
import { ErrorAlert } from './admin/ErrorAlert';

// Nobody registers with a password.
const ALL = ['login', 'signup', 'signup_access'];
const OPTIONS = { sso: ALL, otp: ALL, password: ['login'] };
const GUIDE = 'https://github.com/cibrandocampo/nexus-home/blob/main/platform/docs/nas-login.md';
// Every account opens the doors, and with SSO the server does not check the email itself.
const HINTS = { sso: { signup_access: 'access.hint.signup_access_sso' } };

// One way to sign in. It has one level (`off`, or one of its options); on screen, signing in is a
// tick, and so is each kind of registration, which needs it and leaves the other out.
function Method({ method, level, missing, onChange }) {
  const { t } = useTranslation();
  const name = t(`users.method.${method}`);
  return (
    <Section title={name}>
      <Text c="dimmed">{t(`users.method.hint.${method}`)}</Text>
      {missing && (
        <Text>
          {t('access.notConfigured')}{' '}
          <Anchor href={GUIDE} target="_blank" rel="noopener noreferrer">
            {t('access.guide')}
          </Anchor>
        </Text>
      )}
      {OPTIONS[method].map((option) => (
        <Checkbox
          key={option}
          label={t(`access.${option}`)}
          aria-label={`${t(`access.${option}`)}, ${name}`}
          description={t(HINTS[method]?.[option] ?? `access.hint.${option}`)}
          checked={option === 'login' ? level !== 'off' : level === option}
          disabled={missing || (option !== 'login' && level === 'off')}
          onChange={(event) => onChange(option, event.currentTarget)}
        />
      ))}
    </Section>
  );
}

// What each way to sign in allows.
export function AccessPage() {
  const { t } = useTranslation();
  const { data, error } = useAccess();
  const change = useUpdateAccess();
  const turnOff = useUpdateAccess();
  const [turningOff, setTurningOff] = useState(null); // the method
  const checkbox = useRef(null);

  const onChange = (method) => (option, input) => {
    if (option === 'login' && !input.checked && data.accounts[method] > 0) {
      turnOff.reset();
      checkbox.current = input;
      return setTurningOff(method);
    }
    const without = option === 'login' ? 'off' : 'login';
    change.mutate({ [method]: input.checked ? option : without });
  };
  const close = () => {
    setTurningOff(null);
    setTimeout(() => checkbox.current.focus());
  };

  return (
    <Stack gap="lg" maw={560}>
      <Title order={1}>{t('access.title')}</Title>
      <Anchor component={Link} to="/settings">
        {t('users.backToSettings')}
      </Anchor>
      <ErrorAlert error={change.error} />
      {data ? (
        Object.keys(OPTIONS).map((method) => (
          <Method
            key={method}
            method={method}
            level={data.levels[method]}
            missing={method === 'sso' && !data.sso_configured}
            onChange={onChange(method)}
          />
        ))
      ) : error && !isConnectionProblem(error) ? (
        <DeviceErrorAlert error={error} focused={false} />
      ) : (
        <Loader aria-label={t('common.loading')} />
      )}
      {turningOff && (
        <ConfirmDialog
          title={t('access.turnOff.title')}
          message={t('access.turnOff.confirm', {
            method: t(`users.method.${turningOff}`),
            count: data.accounts[turningOff],
          })}
          confirm={t('access.turnOff.submit')}
          mutation={turnOff}
          onConfirm={() => turnOff.mutate({ [turningOff]: 'off' }, { onSuccess: close })}
          onClose={close}
        />
      )}
    </Stack>
  );
}
