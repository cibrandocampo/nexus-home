import {
  Button,
  Group,
  Loader,
  Modal,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { useTranslation } from 'react-i18next';

import { focusFirstError } from '../../components/newPasswordRules';
import { LANGUAGE_NAMES, LANGUAGES } from '../../i18n';
import { EMAIL_SHAPE } from '../emailShape';
import { useAccess } from './accessApi';
import { ErrorAlert } from './ErrorAlert';
import { methodOf } from './methodOf';
import classes from './UserDialogs.module.css';

// What an administrator can give an account. Moving to SSO is up to its person, and there is no way back.
const METHODS = ['otp', 'password'];
const NEW_USER = {
  email: '',
  first_name: '',
  last_name: '',
  role: 'user',
  language: 'en',
};

// What the form edits. An account that is not finished has access too: its person has the link.
const valuesOf = (user) => ({
  email: user.email,
  first_name: user.first_name,
  last_name: user.last_name,
  role: user.role,
  auth_method: user.auth_method,
  language: user.language,
  is_active: user.state !== 'deactivated',
});

// `closed`: without access nobody gets a link; the one that is sent comes with giving it back.
function MethodHint({ user, method, closed }) {
  const { t } = useTranslation();
  if (method === user?.auth_method) return null;
  return (
    <Text size="sm" c="dimmed" role="status">
      {user && `${t('users.edit.methodWarning')} `}
      {!(closed && method === 'password') && t(`users.method.hint.${method}`)}
      {user && !closed && method === 'password' && ` ${t('users.edit.passwordWarning')}`}
    </Text>
  );
}

// `methods`: the ones that are on, and the one the account has even if it is off.
function UserForm({ user, methods, mutation, onSave, onClose }) {
  const { t } = useTranslation();
  const sso = user?.auth_method === 'sso';
  const opened = user ? valuesOf(user) : { ...NEW_USER, auth_method: methods[0] };
  const form = useForm({
    initialValues: opened,
    validate: {
      email: (value) => (EMAIL_SHAPE.test(value.trim()) ? null : t('login.errors.invalid_email')),
    },
  });

  // An edit sends only what changed: what another administrator did meanwhile stays.
  const submit = form.onSubmit((values) => {
    const body = {
      ...values,
      email: values.email.trim(),
      first_name: values.first_name.trim(),
      last_name: values.last_name.trim(),
    };
    const initial = form.getInitialValues();
    onSave(
      user
        ? Object.fromEntries(
            Object.entries(body).filter(([name, value]) => value !== initial[name]),
          )
        : body,
    );
  }, focusFirstError(form));

  return (
    <form onSubmit={submit} noValidate>
      <Stack>
        <TextInput
          label={t('login.email')}
          type="email"
          autoComplete="off"
          data-autofocus
          required
          description={sso && t('users.ssoEmailHint')}
          {...form.getInputProps('email')}
        />
        <Group grow>
          <TextInput
            label={t('welcome.firstName')}
            autoComplete="off"
            {...form.getInputProps('first_name')}
          />
          <TextInput
            label={t('welcome.lastName')}
            autoComplete="off"
            {...form.getInputProps('last_name')}
          />
        </Group>
        <Select
          label={t('users.role')}
          data={['user', 'admin'].map((value) => ({ value, label: t(`roles.${value}`) }))}
          allowDeselect={false}
          {...form.getInputProps('role')}
        />
        {sso ? (
          <div>
            <Text size="sm" fw={500}>
              {t('users.method.label')}
            </Text>
            <Text className={classes.method}>{methodOf(t, user)}</Text>
          </div>
        ) : (
          <Select
            label={t('users.method.label')}
            data={methods.map((value) => ({ value, label: t(`users.method.${value}`) }))}
            allowDeselect={false}
            {...form.getInputProps('auth_method')}
          />
        )}
        <MethodHint
          user={user}
          method={form.values.auth_method}
          closed={Boolean(user) && !form.values.is_active}
        />
        <Select
          label={t('language.label')}
          data={LANGUAGES.map((value) => ({ value, label: LANGUAGE_NAMES[value] }))}
          allowDeselect={false}
          {...form.getInputProps('language')}
        />
        {user && (
          <Switch
            label={t('users.edit.access')}
            aria-label={t('users.edit.access')} // the hint is its description, not part of its name
            description={t('users.edit.accessHint')}
            {...form.getInputProps('is_active', { type: 'checkbox' })}
          />
        )}
        <ErrorAlert error={mutation.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={mutation.isPending}>
            {user ? t('common.save') : t('users.create.submit')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

// Create (no `user`) or edit (`user`) an account.
export function UserFormDialog({ user, mutation, onSave, onClose }) {
  const { t } = useTranslation();
  const { data: access, error } = useAccess();
  const methods = METHODS.filter(
    (method) => access?.levels[method] !== 'off' || method === user?.auth_method,
  );
  return (
    <Modal
      closeButtonProps={{ 'aria-label': t('common.close') }}
      opened
      onClose={onClose}
      title={user ? t('users.edit.title') : t('users.create.title')}
    >
      {access && !user && methods.length === 0 ? (
        <Text>{t('users.noMethod')}</Text>
      ) : access ? (
        <UserForm
          user={user}
          methods={methods}
          mutation={mutation}
          onSave={onSave}
          onClose={onClose}
        />
      ) : error ? (
        <ErrorAlert error={error} />
      ) : (
        <Loader aria-label={t('common.loading')} />
      )}
    </Modal>
  );
}
