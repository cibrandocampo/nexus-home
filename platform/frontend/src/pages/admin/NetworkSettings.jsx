import { Anchor, Button, Group, Loader, Modal, Stack, Text, TextInput } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import { useEffect, useRef, useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { isConnectionProblem } from '../../api/client';
import { DeviceErrorAlert } from '../../devices/DeviceErrorAlert';
import { useNetworkSettings, useSaveNetworkSettings } from './networkSettingsApi';
import { Service, Value } from './Service';

// Addresses, not prose.
const ADDRESS = {
  autoComplete: 'off',
  autoCapitalize: 'none',
  autoCorrect: 'off',
  spellCheck: false,
  inputMode: 'url',
};
const SCHEME = 'http://';

// What is wrong with an address, as the API would say it (`invalid_device_address`, `reason`), to
// say it before asking to confirm; the API has the last word.
function addressProblem(value) {
  const [host, port, ...rest] = value.replace(SCHEME, '').replace(/\/$/, '').split(':');
  const bytes = host.split('.');
  if (bytes.length !== 4 || !bytes.every((b) => /^(0|[1-9]\d{0,2})$/.test(b) && b < 256))
    return 'not_ipv4';
  const [a, b] = bytes.map(Number);
  if (a !== 10 && !(a === 172 && b >= 16 && b < 32) && !(a === 192 && b === 168))
    return 'not_private';
  return rest.length === 0 && /^\d{1,5}$/.test(port) && port >= 1 && port <= 65535 ? null : 'port';
}

// Its dialog mounts the form on every opening: it always starts from what is stored.
function EditDialog({ title, opened, onClose, children }) {
  const { t } = useTranslation();
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={title}
      closeButtonProps={{ 'aria-label': t('common.close') }}
    >
      {children}
    </Modal>
  );
}

function useSaved(onClose) {
  const { t } = useTranslation();
  return () => {
    notifications.show({ color: 'teal', message: t('settings.saved') });
    onClose();
  };
}

function NetworksForm({ ranges, onClose }) {
  const { t } = useTranslation();
  const save = useSaveNetworkSettings();
  const saved = useSaved(onClose);
  const [value, setValue] = useState(ranges.join(', '));
  const [problem, setProblem] = useState(null);
  const field = useRef(null);

  const refuse = (text) => {
    setProblem(text);
    field.current.focus();
  };
  const submit = (event) => {
    event.preventDefault();
    const list = value.split(',').flatMap((range) => range.trim() || []);
    if (list.length === 0) return refuse(t('settings.networks.invalid.empty'));
    save.mutate(
      { scan_ranges: list },
      {
        onSuccess: saved,
        onError: ({ code }) => {
          if (code === 'scan_too_large') refuse(t('settings.networks.invalid.tooLarge'));
          else if (['invalid_scan_ranges', 'validation_error'].includes(code))
            refuse(t('settings.networks.invalid.format'));
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate>
      <Stack>
        <TextInput
          ref={field}
          label={t('settings.networks.label')}
          description={t('settings.networks.help')}
          placeholder="10.1.2.0/23, 192.168.1.0/24"
          value={value}
          onChange={(event) => {
            setValue(event.currentTarget.value);
            setProblem(null);
          }}
          error={problem}
          data-autofocus
          {...ADDRESS}
        />
        {!problem && <DeviceErrorAlert error={save.error} />}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={save.isPending}>
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

// No board pushes. With an address outside the network they do: that is only a warning.
const isBlocked = (problem) => Boolean(problem) && problem !== 'device_base_url_not_private';

// Two steps in one dialog: the address, then what saving it means. Every board that pushes here is
// told, and sends its key there.
function AddressForm({ settings, onClose }) {
  const { t, i18n } = useTranslation();
  const save = useSaveNetworkSettings();
  const saved = useSaved(onClose);
  const stored = settings.device_base_url ?? '';
  // An imported address may have no port (80): the API wants it said.
  const [value, setValue] = useState(/:\d+$/.test(stored) || !stored ? stored : `${stored}:80`);
  const [problem, setProblem] = useState(null);
  const [asking, setAsking] = useState(false);
  const field = useRef(null);
  const question = useRef(null);
  const moved = useRef(false); // the first focus is the dialog's
  const address = value.trim();
  // Not the ones the address is not for: old firmware, or known to push to another platform.
  const boards = settings.boards.filter((b) => !['polled', 'elsewhere'].includes(b.status));

  // Without an address they have not been asked: one may turn out to push to another platform.
  const unknown = boards.length > 0 && isBlocked(settings.address_problem);

  useEffect(() => {
    if (moved.current) (asking ? question : field).current.focus();
    moved.current = true;
  }, [asking]);

  const refuse = (reason) => {
    setProblem(t(`settings.address.invalid.${reason}`));
    setAsking(false);
    field.current?.focus();
  };
  const next = (event) => {
    event.preventDefault();
    const reason = address && addressProblem(address);
    if (reason) refuse(reason);
    else setAsking(true);
  };
  const confirm = () =>
    save.mutate(
      { device_base_url: address },
      {
        onSuccess: saved,
        onError: ({ code, extra }) => {
          if (code === 'invalid_device_address') refuse(extra.reason);
        },
      },
    );

  if (asking) {
    const names = new Intl.ListFormat(i18n.language).format(boards.map((b) => b.name));
    const kind = address ? 'use' : 'remove';
    return (
      <Stack>
        <Stack gap="xs" ref={question} tabIndex={-1} style={{ outline: 'none' }}>
          <Text>{t(`settings.address.confirm.${kind}`, { address })}</Text>
          {address && names && <Text>{t('settings.address.confirm.boards', { names })}</Text>}
          {address && unknown && <Text>{t('settings.address.confirm.elsewhere')}</Text>}
          {address && <Text>{t('settings.address.confirm.updates')}</Text>}
        </Stack>
        <DeviceErrorAlert error={save.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setAsking(false)} disabled={save.isPending}>
            {t('settings.address.back')}
          </Button>
          <Button color={address ? undefined : 'red'} loading={save.isPending} onClick={confirm}>
            {t(`settings.address.${kind}`)}
          </Button>
        </Group>
      </Stack>
    );
  }
  return (
    <form onSubmit={next} noValidate>
      <Stack>
        <TextInput
          ref={field}
          label={t('settings.address.label')}
          description={t('settings.address.help')}
          placeholder="http://10.1.0.10:9100"
          value={value}
          onChange={(event) => {
            setValue(event.currentTarget.value);
            setProblem(null);
          }}
          error={problem}
          data-autofocus
          {...ADDRESS}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit">{t('settings.address.next')}</Button>
        </Group>
      </Stack>
    </form>
  );
}

// What each board does with the address, one line per answer; the ones to look at lead to the board.
function Boards({ boards }) {
  const { t } = useTranslation();
  const pushing = boards.filter((board) => board.status !== 'polled');
  const sending = pushing.filter((board) => board.status === 'sending').length;
  return (
    <>
      {pushing.length > 0 && (
        <Value>{t('settings.address.sending', { count: pushing.length, sending })}</Value>
      )}
      {boards
        .filter(({ status }) => !['sending', 'polled'].includes(status))
        .map(({ id, name, status }) => (
          <Value key={id} problem={['failing', 'refused'].includes(status)}>
            <Trans
              i18nKey={`settings.address.board.${status}`}
              values={{ name }}
              shouldUnescape
              components={{
                board: <Anchor component={Link} to={`/devices/${id}`} size="sm" c="inherit" />,
              }}
            />
          </Value>
        ))}
    </>
  );
}

function Networks({ settings }) {
  const { t } = useTranslation();
  const [opened, dialog] = useDisclosure(false);
  const ranges = settings.scan_ranges;
  return (
    <Service
      name={t('settings.networks.title')}
      onEdit={dialog.open}
      editLabel={t('settings.networks.edit')}
    >
      <Value>{ranges.join(', ') || t('settings.networks.none')}</Value>
      <EditDialog title={t('settings.networks.title')} opened={opened} onClose={dialog.close}>
        <NetworksForm ranges={ranges} onClose={dialog.close} />
      </EditDialog>
    </Service>
  );
}

function Address({ settings }) {
  const { t } = useTranslation();
  const [opened, dialog] = useDisclosure(false);
  const problem = settings.address_problem;
  const blocked = isBlocked(problem);
  return (
    <Service
      name={t('settings.address.title')}
      onEdit={dialog.open}
      editLabel={t('settings.address.edit')}
    >
      {settings.device_base_url && <Value>{settings.device_base_url}</Value>}
      <div role="status">
        {problem && (
          <Value problem={problem !== 'device_base_url_missing'}>
            {t(`settings.address.problem.${problem}`)}
          </Value>
        )}
        {!blocked && <Boards boards={settings.boards} />}
      </div>
      <EditDialog title={t('settings.address.title')} opened={opened} onClose={dialog.close}>
        <AddressForm settings={settings} onClose={dialog.close} />
      </EditDialog>
    </Service>
  );
}

// Settings → Services: where a scan looks for boards, and where the boards reach this app.
export function NetworkSettings() {
  const { t } = useTranslation();
  const { data, error } = useNetworkSettings();
  if (data)
    return (
      <>
        <Networks settings={data} />
        <Address settings={data} />
      </>
    );
  return (
    <Service name={t('settings.networks.title')}>
      {error && !isConnectionProblem(error) ? (
        <DeviceErrorAlert error={error} focused={false} />
      ) : (
        <Loader size="sm" aria-label={t('common.loading')} />
      )}
    </Service>
  );
}
