import { MantineProvider } from '@mantine/core';
import { Notifications } from '@mantine/notifications';
import { QueryClientProvider } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { I18nextProvider } from 'react-i18next';

import { createQueryClient, installRecovery } from './api/queryClient';
import i18n from './i18n';
import { colorSchemeManager, cssVariablesResolver, theme } from './theme';

// `env="test"` turns off Mantine transitions and portals (tests only).
export function Providers({ children, queryClient, env }) {
  const [client] = useState(() => queryClient ?? createQueryClient());
  // Reload what a connection problem interrupted, after every check that finds the platform again.
  useEffect(() => installRecovery(client), [client]);

  return (
    <I18nextProvider i18n={i18n}>
      <MantineProvider
        theme={theme}
        colorSchemeManager={colorSchemeManager}
        cssVariablesResolver={cssVariablesResolver}
        defaultColorScheme="auto"
        env={env}
      >
        <Notifications position="top-right" />
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      </MantineProvider>
    </I18nextProvider>
  );
}
