import {
  Alert,
  Button,
  Group,
  Input,
  Modal,
  NumberInput,
  PasswordInput,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { notifications } from '@mantine/notifications';
import { useEffect, useImperativeHandle, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useAuth } from '../../auth/useAuth';
import { DeviceErrorAlert } from '../../devices/DeviceErrorAlert';
import { useSaveEmailSettings, useTestEmailSettings } from './emailSettingsApi';

const SECURITY = ['starttls', 'ssl', 'none'];
// Choosing a security proposes its usual port, unless the port was somebody's own choice.
const USUAL_PORT = { starttls: 587, ssl: 465 };
const FAILURES = ['connect', 'tls', 'auth', 'sender_refused', 'recipient_refused'];
// The stored password only goes to the server it was saved for (the API refuses anything else).
const SERVER_FIELDS = ['host', 'port', 'security', 'username'];
// Identifiers, not prose; and not the admin's own account for the browser to fill in.
const IDENTIFIER = {
  autoComplete: 'off',
  autoCapitalize: 'none',
  autoCorrect: 'off',
  spellCheck: false,
};

const toValues = (settings) => ({
  host: settings.host,
  port: settings.port,
  security: settings.security,
  username: settings.username,
  password: '',
  sender: settings.sender,
  subject_prefix: settings.subject_prefix,
});

function EmailForm({ settings, stayed, guard, onClose }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const save = useSaveEmailSettings();
  const test = useTestEmailSettings();
  const [removePassword, setRemovePassword] = useState(false);
  const [tested, setTested] = useState(null); // the values of the last test that worked
  const tr = (key, options) => t(`settings.emailServer.${key}`, options);

  const trimmed = (values) => ({
    ...values,
    host: values.host.trim(),
    username: values.username.trim(),
    sender: values.sender.trim(),
    subject_prefix: values.subject_prefix.trim(),
  });
  const otherServer = (values) =>
    SERVER_FIELDS.some((field) => trimmed(values)[field] !== settings[field]);
  // Whether the stored password is no use for these values, so it must be typed (or removed).
  const passwordNeeded = (values) =>
    settings.password_set &&
    !removePassword &&
    Boolean(values.host.trim() && values.username.trim()) &&
    (otherServer(values) || settings.password_unreadable);

  // Without a user there is nothing to log in with: the stored password goes too.
  const dropsPassword = (values) =>
    settings.password_set && Boolean(values.host.trim()) && !values.username.trim();

  const form = useForm({
    initialValues: toValues(settings),
    validate: {
      port: (value) =>
        Number.isInteger(value) && value >= 1 && value <= 65535 ? null : tr('invalid.port'),
      username: (value, values) =>
        values.host.trim() && values.password && !value.trim() ? tr('invalid.userMissing') : null,
      password: (value, values) =>
        passwordNeeded(values) && !value ? tr('invalid.passwordNeeded') : null,
      sender: (value, values) =>
        values.host.trim() && !value.trim() ? tr('invalid.sender') : null,
    },
    // The result on screen is about the values that were tested, not about the new ones.
    onValuesChange: () => test.reset(),
  });

  const toBody = (values) => {
    const { password, ...body } = trimmed(values);
    if (password) return { ...body, password };
    if (removePassword || dropsPassword(values)) return { ...body, password: '' };
    return body; // no password in the body: the stored one stays
  };

  const focusFirst = (errors) => {
    const first = Object.keys(form.getValues()).find((field) => errors[field]);
    if (first) form.getInputNode(first)?.focus();
  };

  // What the API refused, on its field; anything else is shown above the buttons.
  const onError = (error) => {
    const errors = {};
    if (error.code === 'password_required') errors.password = tr('invalid.passwordNeeded');
    for (const detail of error.code === 'validation_error' ? error.details : []) {
      const field = detail.loc.at(-1);
      errors[field] = tr(`invalid.${field}`, { defaultValue: tr('invalid.other') });
    }
    form.setErrors(errors);
    focusFirst(errors);
  };

  const submit = form.onSubmit((values) => {
    test.reset();
    save.mutate(toBody(values), {
      onSuccess: () => {
        notifications.show({ color: 'teal', message: tr('saved') });
        onClose();
      },
      onError,
    });
  }, focusFirst);

  const sendTest = () => {
    save.reset();
    const { errors } = form.validate();
    if (!form.getValues().host.trim()) errors.host = tr('invalid.hostMissing');
    if (Object.keys(errors).length > 0) {
      form.setErrors(errors);
      focusFirst(errors);
      return;
    }
    const body = toBody(form.getValues());
    test.mutate(body, { onSuccess: () => setTested(JSON.stringify(body)), onError });
  };

  const chooseSecurity = (security) => {
    const { port, security: before } = form.getValues();
    const usual = USUAL_PORT[security];
    form.setFieldValue('security', security);
    if (usual && Object.values(USUAL_PORT).includes(port) && before !== security)
      form.setFieldValue('port', usual);
  };

  const { values } = form;
  const off = !values.host.trim();
  const goes = removePassword || (dropsPassword(values) && !values.password);
  const keepsPassword = settings.password_set && !goes && !passwordNeeded(values);
  // An admin who signs in with an emailed code can lock everyone out with a wrong server.
  const risky =
    user.auth_method === 'otp' && form.isDirty() && tested !== JSON.stringify(toBody(values));
  // Asked when somebody tries to close it, not kept as state: a key can come before the next render.
  const isDirty = () => form.isDirty() || removePassword;
  useImperativeHandle(guard, () => ({ isDirty }));
  const explains = stayed > 0 && isDirty();
  // Brings the reason into view, on a phone too, and reads it out with the button.
  const cancel = useRef(null);
  useEffect(() => {
    if (stayed > 0) cancel.current.focus();
  }, [stayed]);
  const alertFor = (error) =>
    error && !['validation_error', 'password_required'].includes(error.code) ? error : null;

  return (
    <form onSubmit={submit} noValidate aria-label={tr('title')}>
      <Stack>
        <Text size="sm" c="dimmed">
          {tr('help')}
        </Text>
        {settings.password_unreadable && !removePassword && (
          <Alert color="red">{tr('unreadable')}</Alert>
        )}
        <TextInput
          label={tr('host')}
          description={tr('hostHelp')}
          placeholder="smtp.example.com"
          data-autofocus
          inputMode="url"
          {...IDENTIFIER}
          {...form.getInputProps('host')}
        />
        <Input.Wrapper label={tr('security')} labelElement="div" id="email-security">
          <SegmentedControl
            fullWidth
            mt={4}
            aria-labelledby="email-security-label"
            data={SECURITY.map((value) => ({ value, label: tr(`securityModes.${value}`) }))}
            value={values.security}
            onChange={chooseSecurity}
          />
        </Input.Wrapper>
        <NumberInput
          label={tr('port')}
          min={1}
          max={65535}
          allowDecimal={false}
          allowNegative={false}
          clampBehavior="none"
          hideControls
          {...form.getInputProps('port')}
        />
        <TextInput
          label={tr('username')}
          description={tr('usernameHelp')}
          {...IDENTIFIER}
          {...form.getInputProps('username')}
        />
        <Stack gap="xs">
          <PasswordInput
            label={tr('password')}
            description={passwordNeeded(values) ? tr('passwordAgain') : undefined}
            placeholder={keepsPassword ? tr('passwordSaved') : undefined}
            autoComplete="new-password"
            {...form.getInputProps('password')}
          />
          {settings.password_set && (
            <Group>
              {!dropsPassword(values) && (
                <Button
                  size="xs"
                  variant="default"
                  onClick={() => {
                    setRemovePassword(!removePassword);
                    form.setFieldValue('password', '');
                    test.reset();
                  }}
                >
                  {tr(removePassword ? 'passwordKeep' : 'passwordRemove')}
                </Button>
              )}
              {goes && <Text size="sm">{tr('passwordRemoved')}</Text>}
            </Group>
          )}
        </Stack>
        <TextInput
          label={tr('sender')}
          description={tr('senderHelp')}
          placeholder="nexusHome <no-reply@example.com>"
          {...IDENTIFIER}
          {...form.getInputProps('sender')}
        />
        <TextInput
          label={tr('subject')}
          description={tr('subjectHelp')}
          placeholder="[nexus-home]"
          maxLength={50}
          autoComplete="off"
          {...form.getInputProps('subject_prefix')}
        />
        {risky && <Alert color="slate">{tr(off ? 'riskOff' : 'risk')}</Alert>}
        <div role="status">
          {test.isSuccess && <Alert color="teal">{tr('testSent', { email: user.email })}</Alert>}
        </div>
        {test.error?.code === 'email_test_failed' ? (
          <TestFailure error={test.error} />
        ) : (
          <DeviceErrorAlert error={alertFor(test.error)} />
        )}
        <DeviceErrorAlert error={alertFor(save.error)} />
        {explains && (
          <Text size="sm" id="email-unsaved">
            {t('settings.unsaved')}
          </Text>
        )}
        <Group justify="space-between">
          <Button variant="default" onClick={sendTest} loading={test.isPending}>
            {tr('test')}
          </Button>
          <Group>
            <Button
              variant="default"
              onClick={onClose}
              ref={cancel}
              aria-describedby={explains ? 'email-unsaved' : undefined}
            >
              {t('common.cancel')}
            </Button>
            <Button type="submit" loading={save.isPending}>
              {t('common.save')}
            </Button>
          </Group>
        </Group>
      </Stack>
    </form>
  );
}

// Takes the focus, like DeviceErrorAlert: the button that was pressed lost it while it ran.
function TestFailure({ error }) {
  const { t } = useTranslation();
  const ref = useRef(null);
  useEffect(() => ref.current.focus(), [error]);
  const { reason, smtp_code: code } = error.extra;
  return (
    <Alert color="red" role="alert" ref={ref} tabIndex={-1}>
      {t(`settings.emailServer.failed.${FAILURES.includes(reason) ? reason : 'other'}`)}
      {code && ` ${t('settings.emailServer.failed.code', { code })}`}
    </Alert>
  );
}

// The server the platform sends its emails through (Settings → Services, for admins). With changes
// not saved, Escape or a click outside do not close it: only its buttons do.
export function EmailDialog({ settings, opened, onClose }) {
  const { t } = useTranslation();
  const guard = useRef(null);
  const [stayed, setStayed] = useState(0); // tries to close it: say why it is still open
  const close = () => {
    setStayed(0);
    onClose();
  };
  return (
    <Modal
      opened={opened}
      onClose={() => (guard.current?.isDirty() ? setStayed(stayed + 1) : close())}
      closeButtonProps={{ 'aria-label': t('common.close'), onClick: close }}
      title={t('settings.emailServer.title')}
    >
      <EmailForm settings={settings} stayed={stayed} guard={guard} onClose={close} />
    </Modal>
  );
}
