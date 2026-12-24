import { Alert, Anchor, Badge, Group, Stack, Text } from '@mantine/core';
import { KeyRound, TriangleAlert } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

// Why a board is not being followed as it should. The token first: without it there is no update.
const NOTICES = [
  { key: 'token', when: 'token_refused', color: 'red', icon: KeyRound, section: 'connection' },
  {
    key: 'firmware',
    when: 'firmware_outdated',
    color: 'slate',
    icon: TriangleAlert,
    section: 'firmware',
  },
];

// The device page's notices, with the way to solve each for admins.
export function DeviceNotices({ device, admin }) {
  const { t } = useTranslation();
  return NOTICES.filter(({ when }) => device[when]).map(({ key, color, icon: Icon, section }) => (
    <Alert
      key={key}
      color={color}
      icon={<Icon aria-hidden size={18} />}
      title={t(`device.notices.${key}.title`)}
    >
      <Stack gap="xs" align="flex-start">
        <Text size="sm">{t(`device.notices.${key}.text`)}</Text>
        {admin ? (
          <Anchor component={Link} to={`/devices/${device.id}#${section}`} size="sm">
            {t(`device.notices.${key}.solve`)}
          </Anchor>
        ) : (
          <Text size="sm">{t(`device.notices.${key}.ask`)}</Text>
        )}
      </Stack>
    </Alert>
  ));
}

// The same in a word or two, for the dashboard's card.
export function DeviceBadges({ device }) {
  const { t } = useTranslation();
  const shown = NOTICES.filter(({ when }) => device[when]);
  if (shown.length === 0) return null;
  return (
    <Group gap="xs">
      {shown.map(({ key, color }) => (
        <Badge key={key} variant="light" color={color}>
          {t(`device.notices.${key}.badge`)}
        </Badge>
      ))}
    </Group>
  );
}
