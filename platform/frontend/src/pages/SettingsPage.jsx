import { Button, Loader, Stack, Text, Title } from '@mantine/core';
import { Users } from 'lucide-react';
import { lazy, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { isConnectionProblem } from '../api/client';
import { useAuth } from '../auth/useAuth';
import { DeviceErrorAlert } from '../devices/DeviceErrorAlert';
import { formatAgo, formatDateTime } from '../devices/format';
import { Section } from '../devices/Section';
import { useSystemStatus } from '../system/systemApi';
import classes from './SettingsPage.module.css';

// Admins only: users never download it.
const EmailSection = lazy(() =>
  import('./admin/EmailSection').then((module) => ({ default: module.EmailSection })),
);

// The firmware check's errors people can act on; anything else is just "an error".
const CHECK_ERRORS = ['github_unreachable', 'sync_failed'];

// Rows of [key, value, label]: the label defaults to `settings.fields.<key>`.
function Fields({ rows }) {
  const { t } = useTranslation();
  return (
    <dl className={classes.list}>
      {rows.map(([key, value, label]) => (
        <div key={key} className={classes.row}>
          <dt>{label ?? t(`settings.fields.${key}`)}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

// A moment as "Dec 14, 2026, 3:00 PM (5 minutes ago)", in the user's time zone.
function useMoment() {
  const { i18n } = useTranslation();
  const { user } = useAuth();
  return (iso) =>
    `${formatDateTime(iso, i18n.language, user.timezone)} (${formatAgo(iso, i18n.language)})`;
}

function Status({ status }) {
  const { t } = useTranslation();
  const moment = useMoment();
  const { devices, firmware } = status;
  const check = firmware.checked_at
    ? firmware.ok
      ? t('settings.check.ok')
      : t(`settings.check.${CHECK_ERRORS.includes(firmware.error) ? firmware.error : 'error'}`)
    : null;
  const rows = [
    ['version', status.version],
    ['started', status.started_at ? moment(status.started_at) : null],
    ['devices', t('settings.devicesOnline', { online: devices.online, total: devices.total })],
    ['push', t('settings.pushCount', { push: devices.push, total: devices.total })],
    [
      'tracking',
      t('settings.tracking', { poll: status.poll_interval_s, heartbeat: status.heartbeat_s }),
    ],
    ['lastCheck', firmware.checked_at ? moment(firmware.checked_at) : t('settings.check.never')],
    ['checkResult', check],
    ...Object.entries(firmware.latest).map(([type, version]) => [
      `latest-${type}`,
      version ?? t('settings.noRelease'),
      t('settings.latest', { type: t(`firmware.types.${type}`, { defaultValue: type }) }),
    ]),
  ].filter(([, value]) => value);
  return (
    <Section title={t('settings.status')}>
      <Fields rows={rows} />
    </Section>
  );
}

// Admins only: how the platform is configured.
function Services({ admin }) {
  const { t } = useTranslation();
  const rows = [
    [
      'scanRanges',
      admin.scan_ranges.length ? admin.scan_ranges.join(', ') : t('settings.scanRangesNone'),
    ],
    ['deviceBaseUrl', admin.device_base_url ?? t('settings.deviceBaseUrlNone')],
    [
      'pushReady',
      t(admin.push_ready ? 'settings.pushReady.yes' : `settings.pushReady.${admin.push_blocked}`, {
        defaultValue: t('settings.pushReady.no'),
      }),
    ],
  ];
  return (
    <Section title={t('settings.services')}>
      <Fields rows={rows} />
    </Section>
  );
}

function UsersEntry() {
  const { t } = useTranslation();
  return (
    <Section title={t('users.title')}>
      <Text>{t('settings.usersText')}</Text>
      <div>
        <Button
          component={Link}
          to="/settings/users"
          variant="default"
          leftSection={<Users size={16} aria-hidden />}
        >
          {t('settings.manageUsers')}
        </Button>
      </div>
    </Section>
  );
}

// The platform's settings: its status for everyone and, for admins, its services, mail server and user management.
export function SettingsPage() {
  const { t } = useTranslation();
  const admin = useAuth().user.role === 'admin';
  const { data, error } = useSystemStatus();

  return (
    <Stack gap="lg">
      <Title order={1}>{t('settings.title')}</Title>
      {data ? (
        <>
          <Status status={data} />
          {data.admin && <Services admin={data.admin} />}
        </>
      ) : error && !isConnectionProblem(error) ? (
        <DeviceErrorAlert error={error} />
      ) : (
        <Loader aria-label={t('common.loading')} />
      )}
      {admin && (
        <Suspense fallback={<Loader aria-label={t('common.loading')} />}>
          <EmailSection />
        </Suspense>
      )}
      {admin && <UsersEntry />}
    </Stack>
  );
}
