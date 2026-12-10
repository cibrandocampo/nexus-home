import { Button } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { RefreshCw } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { useRefreshAll } from './devicesApi';

// "Refresh all": reads every board now and says once how it went ("2 of 3 updated").
export function RefreshAllButton({ devices }) {
  const { t } = useTranslation();
  const refresh = useRefreshAll(devices);
  return (
    <Button
      variant="default"
      leftSection={<RefreshCw size={16} aria-hidden />}
      loading={refresh.isPending}
      disabled={devices.length === 0}
      onClick={() =>
        refresh.mutate(undefined, {
          onSuccess: ({ updated, total }) =>
            notifications.show({
              color: updated === total ? 'teal' : 'red',
              message:
                updated === total
                  ? t('device.refreshed')
                  : t('device.refreshedSome', { updated, total }),
            }),
        })
      }
    >
      {t('device.refreshAll')}
    </Button>
  );
}
