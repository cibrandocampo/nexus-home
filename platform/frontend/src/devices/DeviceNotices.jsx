import { Alert, Anchor, Badge, Group, Stack, Text } from '@mantine/core';
import { KeyRound } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

// The device page's notice of a refused token, with the way to solve it for admins.
export function TokenNotice({ device, admin }) {
  const { t } = useTranslation();
  if (!device.token_refused) return null;
  return (
    <Alert
      color="red"
      icon={<KeyRound aria-hidden size={18} />}
      title={t('device.notices.token.title')}
    >
      <Stack gap="xs" align="flex-start">
        <Text size="sm">{t('device.notices.token.text')}</Text>
        {admin ? (
          <Anchor component={Link} to={`/devices/${device.id}#connection`} size="sm">
            {t('device.notices.token.solve')}
          </Anchor>
        ) : (
          <Text size="sm">{t('device.notices.token.ask')}</Text>
        )}
      </Stack>
    </Alert>
  );
}

// The same in a word or two, for the dashboard's card.
export function TokenBadge({ device }) {
  const { t } = useTranslation();
  if (!device.token_refused) return null;
  return (
    <Group>
      <Badge variant="light" color="red">
        {t('device.notices.token.badge')}
      </Badge>
    </Group>
  );
}
