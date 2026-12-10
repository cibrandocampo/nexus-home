import { Stack, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

// The platform's settings: its status for everyone and, for admins, user management.
export function SettingsPage() {
  const { t } = useTranslation();

  return (
    <Stack gap="lg">
      <Title order={1}>{t('settings.title')}</Title>
    </Stack>
  );
}
