import { Alert, Button, Stack, Text, Title } from '@mantine/core';
import { useForm } from '@mantine/form';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation, useNavigate } from 'react-router';

import { useAuth } from '../auth/useAuth';
import { AuthLayout } from '../components/AuthLayout';
import { focusOnMount } from '../components/focusOnMount';
import { NewPasswordFields } from '../components/NewPasswordFields';
import { focusFirstError, newPasswordRules } from '../components/newPasswordRules';

const ERRORS = ['method_off', 'rate_limited'];

function ChoosePassword({ token, onInvalid }) {
  const { t } = useTranslation();
  const { status, choosePassword } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState(null);
  const form = useForm({
    initialValues: { new_password: '', confirm: '' },
    validate: newPasswordRules(t),
  });

  const save = form.onSubmit(async ({ new_password: password }) => {
    setError(null);
    try {
      await choosePassword({ token, password });
      navigate('/', { replace: true });
    } catch (err) {
      if (err.code === 'invalid_link') return onInvalid();
      if (err.code !== 'weak_password')
        return setError(ERRORS.includes(err.code) ? err.code : 'generic');
      form.setFieldError('new_password', t('profile.password.errors.weak_password'));
      form.getInputNode('new_password')?.focus();
    }
  }, focusFirstError(form));

  return (
    <form onSubmit={save} noValidate>
      <Stack gap="lg">
        <Title order={1}>{t('activate.title')}</Title>
        <NewPasswordFields form={form} inputRef={focusOnMount} />
        {error && (
          <Alert color="red" role="alert">
            {t(`activate.errors.${error}`)}
          </Alert>
        )}
        {/* Not before the session of this browser is known: restoring it later would undo this one. */}
        <Button type="submit" loading={form.submitting || status === 'loading'}>
          {t('activate.save')}
        </Button>
      </Stack>
    </form>
  );
}

// Where the link of the email leads: the person chooses their password and is in, in place of
// whoever was signed in here. The token travels after the `#`, so no server sees it, and leaves the
// address at once, so that neither the history nor a shared screen keeps it.
export function ActivatePage() {
  const { t } = useTranslation();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const [token, setToken] = useState(hash.slice(1));

  // Also a link opened over this same page, which only changes the hash.
  if (hash && token !== hash.slice(1)) setToken(hash.slice(1));
  useEffect(() => {
    if (hash) navigate('/activate', { replace: true });
  }, [hash, navigate]);

  return (
    <AuthLayout>
      {token ? (
        <ChoosePassword key={token} token={token} onInvalid={() => setToken('')} />
      ) : (
        <Stack gap="lg">
          <Title order={1} tabIndex={-1} ref={focusOnMount} style={{ outline: 'none' }}>
            {t('activate.invalid')}
          </Title>
          <Text>{t('activate.invalidText')}</Text>
          <Button component={Link} to="/login" variant="default">
            {t('activate.toSignIn')}
          </Button>
        </Stack>
      )}
    </AuthLayout>
  );
}
