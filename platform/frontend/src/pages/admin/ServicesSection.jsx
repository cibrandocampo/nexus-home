import { Loader } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { useTranslation } from 'react-i18next';

import { isConnectionProblem } from '../../api/client';
import { DeviceErrorAlert } from '../../devices/DeviceErrorAlert';
import { Section } from '../../devices/Section';
import { EmailDialog } from './EmailDialog';
import { useEmailSettings } from './emailSettingsApi';
import { NetworkSettings } from './NetworkSettings';
import { Service, Value } from './Service';
import classes from './ServicesSection.module.css';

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

// Settings → Services, for admins: what the platform works with, each with its own dialog.
export function ServicesSection() {
  const { t } = useTranslation();
  return (
    <Section title={t('settings.services')}>
      <ul className={classes.services}>
        <Email />
        <NetworkSettings />
      </ul>
    </Section>
  );
}
