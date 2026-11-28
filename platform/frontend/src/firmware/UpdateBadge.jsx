import { Badge } from '@mantine/core';
import { useTranslation } from 'react-i18next';

// "Update available: 2.0.7" next to a device's version, when a newer stable release exists.
export function UpdateBadge({ firmware }) {
  const { t } = useTranslation();
  if (!firmware?.update_available) return null;
  return (
    <Badge variant="light" color="slate">
      {t('firmware.available', { version: firmware.latest_version })}
    </Badge>
  );
}
