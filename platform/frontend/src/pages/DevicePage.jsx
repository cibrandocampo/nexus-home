import { Anchor, Button, Group, Loader, SimpleGrid, Stack, Title } from '@mantine/core';
import { Moon, RefreshCw, Sun } from 'lucide-react';
import { lazy, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';

import { isConnectionProblem } from '../api/client';
import { useAuth } from '../auth/useAuth';
import { DeviceNotices } from '../devices/DeviceNotices';
import { useDevice, useRefresh } from '../devices/devicesApi';
import { DoorControl } from '../devices/DoorControl';
import { formatDateTime, formatSeconds, valueAt } from '../devices/format';
import { LightControl } from '../devices/LightControl';
import { OnlineStatus } from '../devices/OnlineStatus';
import { Section } from '../devices/Section';
import { SignalValue } from '../devices/SignalValue';
import { Tracking } from '../devices/Tracking';
import { useTicking } from '../devices/useTicking';
import { useDeviceFirmware } from '../firmware/firmwareApi';
import { UpdateBadge } from '../firmware/UpdateBadge';
import classes from './DevicePage.module.css';

// The admin sections load on demand: users never download them.
const DeviceAdmin = lazy(() =>
  import('./admin/DeviceAdmin').then((module) => ({ default: module.DeviceAdmin })),
);

// A binary sensor or a sensor, in words.
function reading(t, entity, value) {
  if (value === undefined || value === null) return t('entities.unknown');
  if (entity.type === 'binary_sensor')
    return t(`entities.values.${entity.id}.${value}`, {
      defaultValue: t(value ? 'entities.yes' : 'entities.no'),
    });
  return entity.unit ? `${value} ${entity.unit}` : String(value);
}

function Sensors({ device }) {
  const { t } = useTranslation();
  // The WiFi signal is shown with the device's information, in words.
  const sensors = device.entities.filter(
    (e) => (e.type === 'sensor' || e.type === 'binary_sensor') && e.state !== 'wifi.rssi',
  );
  if (sensors.length === 0) return null;
  const night = device.state?.night;
  return (
    <Section title={t('device.sensors')}>
      <dl className={classes.list}>
        {sensors.map((entity) => (
          <div key={entity.id} className={classes.row}>
            <dt>{t(`entities.names.${entity.id}`, { defaultValue: entity.id })}</dt>
            <dd>
              {entity.id === 'light_level' && night !== undefined && (
                <span className={classes.icon}>
                  {night ? <Moon aria-hidden size={16} /> : <Sun aria-hidden size={16} />}
                </span>
              )}
              {reading(t, entity, valueAt(device.state ?? {}, entity.state))}
            </dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

// What the device is and how it is connected: for everyone, each row only when known.
function Information({ device, admin }) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const firmware = useDeviceFirmware(device.id, { enabled: admin });
  const wifi = device.state?.wifi ?? {};
  const { uptimeS } = useTicking(device);
  const rows = [
    [
      'lastSeen',
      device.last_seen_at
        ? formatDateTime(device.last_seen_at, i18n.language, user.timezone)
        : null,
    ],
    ['uptime', uptimeS != null ? formatSeconds(uptimeS, i18n.language) : null],
    ['tracking', <Tracking device={device} admin={admin} />],
    [
      'firmware',
      device.sw_version && (
        <span className={classes.version}>
          {device.sw_version}
          {admin && <UpdateBadge firmware={firmware.data} />}
        </span>
      ),
    ],
    ['modem', device.modem_fw],
    ['ip', wifi.ip],
    // The registered address, when the device was added by name or the board moved.
    ['address', wifi.ip !== device.host ? device.host : null],
    ['mac', device.mac],
    ['network', wifi.ssid], // reported from firmware 2.1.0 on
    ['signal', typeof wifi.rssi === 'number' ? <SignalValue rssi={wifi.rssi} /> : null],
    ['model', device.model],
    ['id', device.device_id],
    ['resetReason', device.reset_reason],
  ].filter(([, value]) => value);
  return (
    <Section title={t('device.about')} id="information">
      <dl className={classes.list}>
        {rows.map(([key, value]) => (
          <div key={key} className={classes.row}>
            <dt>{t(`device.fields.${key}`)}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

function RefreshButton({ device }) {
  const { t } = useTranslation();
  const refresh = useRefresh(device);
  return (
    <Button
      variant="default"
      leftSection={<RefreshCw size={16} aria-hidden />}
      loading={refresh.isPending}
      onClick={() => refresh.mutate()}
    >
      {t('device.refresh')}
    </Button>
  );
}

// The one device page: state and controls for everyone, its administration inline for admins.
export function DevicePage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const { user } = useAuth();
  const admin = user.role === 'admin';
  const { data: device, isPending, error } = useDevice(id);

  // A connection problem is not this page's answer: keep the device on screen, or wait (the connection
  // store checks and the recovery asks again).
  if (isPending || (!device && isConnectionProblem(error))) {
    return <Loader aria-label={t('common.loading')} />;
  }
  if ((error && !isConnectionProblem(error)) || !device) {
    return (
      <Stack>
        <Title order={1}>{t('device.notFound')}</Title>
        <Anchor component={Link} to="/">
          {t('notFound.back')}
        </Anchor>
      </Stack>
    );
  }
  const covers = device.entities.filter((e) => e.type === 'cover');
  const lights = device.entities.filter((e) => e.type === 'light');

  return (
    <Stack>
      <Group justify="space-between" wrap="wrap" gap="xs" align="center">
        <Stack gap={4}>
          <Title order={1}>{device.name}</Title>
          <OnlineStatus device={device} />
        </Stack>
        <RefreshButton device={device} />
      </Group>
      <DeviceNotices device={device} admin={admin} />
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
        {covers.map((entity) => (
          <Section key={entity.id} title={t('device.door')}>
            <DoorControl device={device} entity={entity} />
          </Section>
        ))}
        {lights.map((entity) => (
          <Section key={entity.id} title={t('device.light')}>
            <LightControl device={device} entity={entity} withDuration />
          </Section>
        ))}
        <Sensors device={device} />
        <Information device={device} admin={admin} />
      </SimpleGrid>
      <Anchor component={Link} to={`/devices/${device.id}/history`}>
        {t('device.history')}
      </Anchor>
      {admin && (
        <Suspense fallback={<Loader aria-label={t('common.loading')} />}>
          <DeviceAdmin device={device} />
        </Suspense>
      )}
    </Stack>
  );
}
