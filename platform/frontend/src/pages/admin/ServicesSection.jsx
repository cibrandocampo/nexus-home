import { ActionIcon, Loader, Text } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { Pencil } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { isConnectionProblem } from '../../api/client';
import { DeviceErrorAlert } from '../../devices/DeviceErrorAlert';
import { Section } from '../../devices/Section';
import { EmailDialog } from './EmailDialog';
import { useEmailSettings } from './emailSettingsApi';
import classes from './ServicesSection.module.css';

// One thing the platform works with: its name, its value below and, when it can be changed, a pencil.
function Service({ name, onEdit, editLabel, children }) {
  return (
    <li className={classes.service}>
      <div className={classes.text}>
        <Text fw={600}>{name}</Text>
        {children}
      </div>
      {onEdit && (
        <ActionIcon variant="subtle" size={44} mr={-13} aria-label={editLabel} onClick={onEdit}>
          <Pencil size={18} aria-hidden />
        </ActionIcon>
      )}
    </li>
  );
}

function Value({ problem = false, children }) {
  return (
    <Text size="sm" c={problem ? 'var(--mantine-color-error)' : 'dimmed'} className={classes.value}>
      {children}
    </Text>
  );
}

function Email() {
  const { t } = useTranslation();
  const { data, error } = useEmailSettings();
  const [opened, dialog] = useDisclosure(false);
  return (
    <Service
      name={t('settings.emailServer.title')}
      onEdit={data && dialog.open}
      editLabel={t('settings.emailServer.edit')}
    >
      {data ? (
        <>
          {data.password_unreadable ? (
            <Value problem>{t('settings.emailServer.unreadable')}</Value>
          ) : (
            <Value>{data.host || t('settings.emailServer.none')}</Value>
          )}
          <EmailDialog settings={data} opened={opened} onClose={dialog.close} />
        </>
      ) : error && !isConnectionProblem(error) ? (
        <DeviceErrorAlert error={error} focused={false} />
      ) : (
        <Loader size="sm" aria-label={t('common.loading')} />
      )}
    </Service>
  );
}

function Network({ network }) {
  const { t } = useTranslation();
  const push = network.push_ready ? 'yes' : network.push_blocked;
  return (
    <>
      <Service name={t('settings.fields.scanRanges')}>
        <Value>{network.scan_ranges.join(', ') || t('settings.scanRangesNone')}</Value>
      </Service>
      <Service name={t('settings.fields.deviceBaseUrl')}>
        <Value>{network.device_base_url ?? t('settings.deviceBaseUrlNone')}</Value>
      </Service>
      <Service name={t('settings.fields.pushReady')}>
        <Value>
          {t(`settings.pushReady.${push}`, { defaultValue: t('settings.pushReady.no') })}
        </Value>
      </Service>
    </>
  );
}

// Settings → Services, for admins: what the platform works with, each with its own dialog.
export function ServicesSection({ network }) {
  const { t } = useTranslation();
  return (
    <Section title={t('settings.services')}>
      <ul className={classes.services}>
        <Email />
        {network && <Network network={network} />}
      </ul>
    </Section>
  );
}
