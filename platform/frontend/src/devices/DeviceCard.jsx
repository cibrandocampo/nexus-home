import { Anchor, Divider, Group, Paper, Stack, Title } from '@mantine/core';
import { ChevronRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { useAuth } from '../auth/useAuth';
import { useDeviceFirmware } from '../firmware/firmwareApi';
import { updateMessage } from '../firmware/updateMessage';
import { UpdateLink, UpdateNotice } from '../firmware/UpdateNotice';

import classes from './DeviceCard.module.css';
import { TokenBadge } from './DeviceNotices';
import { DoorControl } from './DoorControl';
import { LightControl } from './LightControl';
import { OnlineStatus } from './OnlineStatus';

// The dashboard's card: the device's door and light with their quick actions.
export function DeviceCard({ device }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const admin = user.role === 'admin';
  // Admins see that a newer release exists, with the way to install it. One message: for an admin it waits
  // for the answer, which may name the version.
  const firmware = useDeviceFirmware(device.id, { enabled: admin });
  const update =
    admin && firmware.isPending ? null : updateMessage(t, { device, firmware: firmware.data });
  const covers = device.entities.filter((e) => e.type === 'cover');
  const lights = device.entities.filter((e) => e.type === 'light');

  return (
    <Paper
      withBorder
      p="md"
      radius="md"
      component="article"
      aria-labelledby={`device-${device.id}`}
    >
      <Stack gap="md">
        {/* The whole header opens the device page; the controls below stay outside the link. */}
        <Link
          to={`/devices/${device.id}`}
          className={classes.header}
          aria-labelledby={`device-${device.id}`}
          aria-describedby={`device-${device.id}-status`}
          data-card-header
        >
          <Title order={2} size="h3" id={`device-${device.id}`}>
            {device.name}
          </Title>
          <Group gap="xs" wrap="nowrap">
            <OnlineStatus device={device} id={`device-${device.id}-status`} />
            <ChevronRight size={18} aria-hidden className={classes.chevron} />
          </Group>
        </Link>
        <TokenBadge device={device} />
        {update && (
          <UpdateNotice
            title={update.title}
            detail={admin ? update.detail : `${update.detail} ${t('firmware.ask')}`}
          >
            {admin && update.kind !== 'running' && (
              <UpdateLink
                to={`/devices/${device.id}#firmware`}
                aria-label={t('firmware.updateDevice', { name: device.name })}
              >
                {t('firmware.update')}
              </UpdateLink>
            )}
          </UpdateNotice>
        )}
        {covers.map((entity) => (
          <DoorControl key={entity.id} device={device} entity={entity} />
        ))}
        {lights.length > 0 && covers.length > 0 && <Divider />}
        {lights.map((entity) => (
          <LightControl key={entity.id} device={device} entity={entity} />
        ))}
        {covers.length + lights.length === 0 && (
          <Anchor component={Link} to={`/devices/${device.id}`}>
            {t('devices.details')}
          </Anchor>
        )}
      </Stack>
    </Paper>
  );
}
