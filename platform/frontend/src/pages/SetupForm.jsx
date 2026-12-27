import { Alert, Button, Stack, Text, TextInput, Title } from '@mantine/core';
import { useForm } from '@mantine/form';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useAuth } from '../auth/useAuth';
import { focusOnMount } from '../components/focusOnMount';
import { NewPasswordFields } from '../components/NewPasswordFields';
import { focusFirstError, newPasswordRules } from '../components/newPasswordRules';
import { EMAIL_SHAPE } from './emailShape';

// Errors about one field, and the key of what it says.
const FIELD_ERRORS = {
  email_taken: ['email', 'setup.errors.email_taken'],
  invalid_email: ['email', 'login.errors.invalid_email'],
  same_password: ['new_password', 'setup.errors.same_password'],
  weak_password: ['new_password', 'profile.password.errors.weak_password'],
};
const FORM_ERRORS = ['method_off', 'locked', 'rate_limited'];

// The first administrator, who has just entered the email and password of the server's `.env`: gives
// their details and a password of their own. `onExpired`: somebody did it meanwhile.
export function SetupForm({ email, password, onExpired }) {
  const { t } = useTranslation();
  const { setUp } = useAuth();
  const [error, setError] = useState(null);
  const required = (value) => (value.trim() ? null : t('welcome.required'));
  const form = useForm({
    initialValues: { first_name: '', last_name: '', email, new_password: '', confirm: '' },
    validate: {
      first_name: required,
      last_name: required,
      email: (value) => (EMAIL_SHAPE.test(value.trim()) ? null : t('login.errors.invalid_email')),
      ...newPasswordRules(t),
    },
  });

  // On success the session exists and AnonymousOnly leaves the login page.
  const save = form.onSubmit(async (values) => {
    setError(null);
    try {
      await setUp({
        email,
        password,
        new_email: values.email.trim(),
        first_name: values.first_name.trim(),
        last_name: values.last_name.trim(),
        new_password: values.new_password,
      });
    } catch (err) {
      if (err.code === 'invalid_credentials') return onExpired();
      const code = err.details?.some(({ loc }) => loc.includes('new_email'))
        ? 'invalid_email'
        : err.code;
      const [field, message] = FIELD_ERRORS[code] ?? [];
      if (!field) return setError(FORM_ERRORS.includes(code) ? code : 'generic');
      form.setFieldError(field, t(message));
      form.getInputNode(field)?.focus();
    }
  }, focusFirstError(form));

  return (
    <form onSubmit={save} noValidate>
      <Stack gap="lg">
        <Title order={1}>{t('setup.title')}</Title>
        <Text c="dimmed">{t('setup.text')}</Text>
        <TextInput
          label={t('welcome.firstName')}
          name="given-name"
          autoComplete="given-name"
          required
          ref={focusOnMount}
          {...form.getInputProps('first_name')}
        />
        <TextInput
          label={t('welcome.lastName')}
          name="family-name"
          autoComplete="family-name"
          required
          {...form.getInputProps('last_name')}
        />
        <TextInput
          label={t('login.email')}
          name="email"
          type="email"
          autoComplete="username"
          spellCheck={false}
          required
          {...form.getInputProps('email')}
        />
        <NewPasswordFields form={form} />
        {error && (
          <Alert color="red" role="alert">
            {t(`login.errors.${error}`)}
          </Alert>
        )}
        <Button type="submit" loading={form.submitting}>
          {t('setup.save')}
        </Button>
      </Stack>
    </form>
  );
}
