import { Alert, Anchor, Button, Group, Loader, Modal, Select, Stack, Text } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation } from 'react-router';

import { isConnectionProblem } from '../../api/client';
import { useAuth } from '../../auth/useAuth';
import { DeviceErrorAlert } from '../../devices/DeviceErrorAlert';
import { formatDateTime } from '../../devices/format';
import { Section } from '../../devices/Section';
import { useCatalogue, useDeviceFirmware, useInstall } from '../../firmware/firmwareApi';
import { resultColor, resultText } from '../../firmware/results';
import { updateMessage } from '../../firmware/updateMessage';
import { UpdateButton, UpdateNotice } from '../../firmware/UpdateNotice';
import { compareVersions } from '../../firmware/version';

const key = (file) => `${file.source}:${file.version}`;

// Stable versions first, test versions (pre-releases and uploads) apart: never offered by default.
function options(t, files) {
  const stable = files.filter((f) => !f.test);
  const test = files.filter((f) => f.test);
  const item = (f) => ({
    value: key(f),
    label: f.source === 'upload' ? t('firmware.uploadLabel', { version: f.version }) : f.version,
  });
  return [
    { group: t('firmware.stable'), items: stable.map(item) },
    { group: t('firmware.testVersions'), items: test.map(item) },
  ].filter((g) => g.items.length > 0);
}

function InstallDialog({ device, firmware, onClose, onInstalled }) {
  const { t } = useTranslation();
  const catalogue = useCatalogue(device.type);
  const install = useInstall(device.id);
  const files = catalogue.data?.items ?? [];
  const latest = files.find((f) => !f.test && f.version === firmware.latest_version);
  // The latest release until the admin picks another (the catalogue may still be loading).
  const [picked, setPicked] = useState(null);
  const chosen = picked ?? (latest ? key(latest) : null);
  const file = files.find((f) => key(f) === chosen);
  const installed = firmware.installed_version;
  const older = file && installed && compareVersions(file.version, installed) < 0;
  const same = file && file.version === installed;
  // The address the board downloads from is not proved: wait, or take the risk when this board has no
  // way to prove it.
  const unproved = install.error?.code === 'device_base_url_unconfirmed' && install.error.extra;
  const anyway =
    unproved.can_accept || (install.isPending && install.variables.unconfirmed_address);
  const start = (accepted) =>
    install.mutate(
      { version: file.version, source: file.source, ...accepted },
      {
        onSuccess: () => {
          onClose();
          onInstalled();
        },
      },
    );

  return (
    <Modal
      opened
      onClose={onClose}
      // After an install the trigger is disabled while it runs: the focus goes to the version line.
      returnFocus={!install.isSuccess}
      title={t('firmware.installTitle', { name: device.name })}
      closeButtonProps={{ 'aria-label': t('common.close') }}
    >
      <Stack>
        {catalogue.isPending && <Loader aria-label={t('common.loading')} />}
        {catalogue.data && files.length === 0 && (
          <Text>
            {t('firmware.noFiles')}{' '}
            <Anchor component={Link} to="/devices/firmware">
              {t('firmware.catalogueLink')}
            </Anchor>
          </Text>
        )}
        {files.length > 0 && (
          <Select
            label={t('firmware.version')}
            placeholder={t('firmware.choose')}
            data={options(t, files)}
            value={chosen}
            onChange={(value) => {
              setPicked(value);
              install.reset(); // the refusal, and the risk, were about the other version
            }}
            allowDeselect={false}
            data-autofocus
          />
        )}
        {file?.test && (
          <Alert color="red" title={t('firmware.testTitle')}>
            {t('firmware.testText')}
          </Alert>
        )}
        {older && (
          <Alert color="red" title={t('firmware.downgradeTitle')}>
            {t('firmware.downgradeText', { installed, version: file.version })}
          </Alert>
        )}
        {same && <Text size="sm">{t('firmware.sameText', { version: installed })}</Text>}
        {file && <Text size="sm">{t('firmware.installText')}</Text>}
        <DeviceErrorAlert
          error={install.error}
          messages={{
            device_base_url_unconfirmed: (
              <>
                {t(`firmware.unproved.${unproved.can_accept ? 'accept' : 'wait'}`)}{' '}
                <Anchor component={Link} to="/settings" size="sm">
                  {t('firmware.unproved.link')}
                </Anchor>
              </>
            ),
          }}
        />
        <Group justify="flex-end">
          {/* Not where "Install" was: a second click there must not take the risk. */}
          {anyway && (
            <Button
              color="red"
              loading={install.isPending}
              onClick={() => start({ unconfirmed_address: true })}
            >
              {t('firmware.unproved.action')}
            </Button>
          )}
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          {!anyway && (
            <Button disabled={!file} loading={install.isPending} onClick={() => start()}>
              {file
                ? t('firmware.installAction', { version: file.version })
                : t('firmware.installShort')}
            </Button>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}

// What the update is doing or how the last one ended: a polite status, so a screen reader hears
// the end of an update without the focus moving.
function UpdateStatus({ firmware }) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const last = firmware.last_update;
  // One status element for the page's life: a live region announces changes to its content.
  return (
    <div role="status">
      {firmware.in_progress && (
        <Group gap="xs" wrap="nowrap">
          <Loader size="sm" aria-hidden />
          <Text>{t('firmware.running', { version: last?.to_version ?? '' })}</Text>
        </Group>
      )}
      {!firmware.in_progress && last?.result && (
        <Text size="sm" c={resultColor(last.result)}>
          {resultText(t, i18n, last)}{' '}
          <Text span c="dimmed" size="sm">
            {t('firmware.when', {
              when: formatDateTime(
                last.finished_at ?? last.started_at,
                i18n.language,
                user.timezone,
              ),
              by: last.by ? (last.by.name ?? t('firmware.unnamed')) : t('firmware.someone'),
            })}
          </Text>
        </Text>
      )}
    </div>
  );
}

// At the top of the device page while an update is needed, else among the admin sections (DevicePage).
export function FirmwareSection({ device, onInstall }) {
  const { t } = useTranslation();
  const installed = useRef(null);
  const firmware = useDeviceFirmware(device.id);
  const [open, setOpen] = useState(false);
  const choose = () => {
    onInstall?.();
    setOpen(true);
  };
  const data = firmware.data;
  const update = firmware.isPending ? null : updateMessage(t, { device, firmware: data });
  const { hash, key: visit } = useLocation();

  // The dashboard's "Update" leads here, before this section exists: jump to it once it does, wherever it is.
  // `visit`: the same link followed again. `nearest`: at the top of the page it is already in view, and the
  // device's name stays too.
  useEffect(() => {
    if (hash === '#firmware')
      document.getElementById('firmware').scrollIntoView({ block: 'nearest' });
  }, [hash, visit]);

  return (
    <Section title={t('firmware.title')} id="firmware" highlight={update !== null}>
      {/* While it runs, the status below says so. */}
      {update && update.kind !== 'running' && (
        <UpdateNotice
          title={update.title}
          detail={[update.detail, !device.online && t('firmware.offline')]
            .filter(Boolean)
            .join(' ')}
        >
          {update.kind === 'available' && device.online && (
            <UpdateButton onClick={choose}>{t('firmware.update')}</UpdateButton>
          )}
        </UpdateNotice>
      )}
      {/* A connection problem is not this section's answer: its data stays, or it waits. */}
      {(firmware.isPending || (!data && isConnectionProblem(firmware.error))) && (
        <Loader aria-label={t('common.loading')} />
      )}
      {firmware.error && !isConnectionProblem(firmware.error) && (
        <DeviceErrorAlert error={firmware.error} focused={false} />
      )}
      {data && (
        <>
          <Text ref={installed} tabIndex={-1}>
            {t('firmware.installed', {
              version: data.installed_version ?? t('firmware.unknown'),
            })}
          </Text>
          {/* The notice already names the version. */}
          {(!data.update_available || data.release_url) && (
            <Text size="sm" c="dimmed">
              {!data.update_available &&
                (data.latest_version
                  ? t('firmware.latest', { version: data.latest_version })
                  : t('firmware.noRelease'))}{' '}
              {data.release_url && (
                <Anchor href={data.release_url} target="_blank" rel="noreferrer" size="sm">
                  {t('firmware.notes')}
                </Anchor>
              )}
            </Text>
          )}
          {data.release_summary && (
            <Text size="sm" style={{ whiteSpace: 'pre-line' }}>
              {data.release_summary}
            </Text>
          )}
          <UpdateStatus firmware={data} />
          <Group>
            <Button
              variant="default"
              onClick={choose}
              disabled={data.in_progress || !device.online}
            >
              {t('firmware.install')}
            </Button>
            {!device.online && !update && (
              <Text size="sm" c="dimmed">
                {t('firmware.offline')}
              </Text>
            )}
          </Group>
        </>
      )}
      {open && (
        <InstallDialog
          device={device}
          firmware={data}
          onClose={() => setOpen(false)}
          onInstalled={() => installed.current?.focus()}
        />
      )}
    </Section>
  );
}
