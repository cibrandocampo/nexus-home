import { Button, Group, Modal, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useSystemStatus } from '../system/systemApi';
import { DeviceErrorAlert } from './DeviceErrorAlert';
import { useTakeOver } from './devicesApi';

// Why a device is polled instead of pushing here (admins see it).
function pollReason(device) {
  if (!device.push_capable) return 'oldFirmware';
  if (device.push_target === 'none') return 'notReady';
  if (device.push_target === 'elsewhere') return 'elsewhere';
  return device.push_state === 'failing' ? 'failing' : 'starting'; // or its first one at a new address
}

function pushesHere(device) {
  return device.push_target === 'own' && device.push_state === 'ok' && device.push_confirmed;
}

// How the platform follows the device: its pushes and a heartbeat, or polling (and why, for admins).
// Admins can take over a board that pushes to another platform.
export function Tracking({ device, admin }) {
  const { t } = useTranslation();
  const status = useSystemStatus().data;
  const [asking, setAsking] = useState(false);
  const takeOver = useTakeOver(device);

  if (pushesHere(device)) {
    return status
      ? t('device.tracking.push', { seconds: status.heartbeat_s })
      : t('device.tracking.pushShort');
  }
  const polled = status
    ? t('device.tracking.poll', { seconds: status.poll_interval_s })
    : t('device.tracking.pollShort');

  function close() {
    setAsking(false);
    takeOver.reset();
  }

  return (
    <Stack gap={4} align="flex-start">
      <span>{polled}</span>
      {admin && (
        <Text size="sm" c="dimmed">
          {t(`device.tracking.reasons.${pollReason(device)}`)}
        </Text>
      )}
      {admin && device.push_target === 'elsewhere' && (
        <Button size="compact-sm" variant="default" onClick={() => setAsking(true)}>
          {t('device.tracking.takeOver')}
        </Button>
      )}
      <Modal
        opened={asking}
        onClose={close}
        title={t('device.tracking.takeOverTitle', { name: device.name })}
        closeButtonProps={{ 'aria-label': t('common.close') }}
      >
        <Stack>
          <Text>{t('device.tracking.takeOverText')}</Text>
          <DeviceErrorAlert error={takeOver.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={close} data-autofocus>
              {t('common.cancel')}
            </Button>
            <Button
              loading={takeOver.isPending}
              onClick={() => takeOver.mutate(undefined, { onSuccess: close })}
            >
              {t('device.tracking.takeOverAction')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
