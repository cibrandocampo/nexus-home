import { Button, Loader, Paper, Stack, Text, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { ChevronDown, ChevronRight, ChevronUp, CircleAlert, Users } from 'lucide-react';
import { lazy, Suspense, useId } from 'react';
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
const ServicesSection = lazy(() =>
  import('./admin/ServicesSection').then((module) => ({ default: module.ServicesSection })),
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

// A moment as "Dec 14, 2026, 15:00 (5 minutes ago)", in the user's time zone.
function useMoment() {
  const { i18n } = useTranslation();
  const { user } = useAuth();
  return (iso) =>
    `${formatDateTime(iso, i18n.language, user.timezone)} (${formatAgo(iso, i18n.language)})`;
}

// What needs somebody: always on show, also with the details folded.
function Problem({ children }) {
  return (
    <div className={classes.problem}>
      <CircleAlert size={18} aria-hidden />
      <Text c="inherit">{children}</Text>
    </div>
  );
}

function Status({ status }) {
  const { t } = useTranslation();
  const moment = useMoment();
  const [more, details] = useDisclosure(false);
  const detailsId = useId();
  const { devices, firmware } = status;
  const failed = CHECK_ERRORS.includes(firmware.error) ? firmware.error : 'error';
  const checkFailed = Boolean(firmware.checked_at) && !firmware.ok;
  const rows = [
    ['version', status.version],
    ['devices', t('settings.devicesOnline', { online: devices.online, total: devices.total })],
    ...Object.entries(firmware.latest).map(([type, version]) => [
      `latest-${type}`,
      version ?? t('settings.noRelease'),
      t('settings.latest', { type: t(`firmware.types.${type}`, { defaultValue: type }) }),
    ]),
  ];
  const rest = [
    ['started', status.started_at && moment(status.started_at)],
    ['push', t('settings.pushCount', { push: devices.push, total: devices.total })],
    [
      'tracking',
      t('settings.tracking', { poll: status.poll_interval_s, heartbeat: status.heartbeat_s }),
    ],
    ['lastCheck', firmware.checked_at ? moment(firmware.checked_at) : t('settings.check.never')],
    ['checkResult', firmware.checked_at && t(`settings.check.${checkFailed ? failed : 'ok'}`)],
  ].filter(([, value]) => value);
  return (
    <Section title={t('settings.status')}>
      <Fields rows={rows} />
      {checkFailed && (
        <Problem>{t('settings.problems.check', { reason: t(`settings.check.${failed}`) })}</Problem>
      )}
      {devices.push_failing > 0 && (
        <Problem>{t('settings.problems.push', { count: devices.push_failing })}</Problem>
      )}
      <div id={detailsId} hidden={!more}>
        <Fields rows={rest} />
      </div>
      <div>
        <Button
          variant="subtle"
          ml="-sm"
          px="sm"
          aria-expanded={more}
          aria-controls={detailsId}
          rightSection={
            more ? <ChevronUp size={16} aria-hidden /> : <ChevronDown size={16} aria-hidden />
          }
          onClick={details.toggle}
        >
          {t(more ? 'settings.showLess' : 'settings.showMore')}
        </Button>
      </div>
    </Section>
  );
}

function UsersEntry() {
  const { t } = useTranslation();
  return (
    <Paper
      component={Link}
      to="/settings/users"
      withBorder
      p="md"
      radius="md"
      className={classes.users}
      aria-label={t('users.title')}
      aria-describedby="settings-users-text"
    >
      <Users size={20} aria-hidden />
      <div className={classes.usersText}>
        <Text fw={650}>{t('users.title')}</Text>
        <Text size="sm" c="dimmed" id="settings-users-text">
          {t('settings.usersText')}
        </Text>
      </div>
      <ChevronRight size={18} aria-hidden />
    </Paper>
  );
}

// The platform's settings: its status for everyone and, for admins, its users above and the services below.
export function SettingsPage() {
  const { t } = useTranslation();
  const admin = useAuth().user.role === 'admin';
  const { data, error } = useSystemStatus();

  return (
    <Stack gap="lg">
      <Title order={1}>{t('settings.title')}</Title>
      {admin && <UsersEntry />}
      {data ? (
        <Status status={data} />
      ) : error && !isConnectionProblem(error) ? (
        <DeviceErrorAlert error={error} />
      ) : (
        <Loader aria-label={t('common.loading')} />
      )}
      {admin && (
        <Suspense fallback={<Loader aria-label={t('common.loading')} />}>
          <ServicesSection network={data?.admin} />
        </Suspense>
      )}
    </Stack>
  );
}
