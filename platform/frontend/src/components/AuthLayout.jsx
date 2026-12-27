import { Box, Group, Stack } from '@mantine/core';

import { BrandMark } from './BrandMark';
import classes from './AuthLayout.module.css';
import { ColorSchemeMenu } from './ColorSchemeMenu';
import { InstallBanner } from './InstallBanner';
import { LanguageMenu } from './LanguageMenu';

// Screens before the app (login, welcome, activate): a narrow, left-aligned column on the page
// background, the brand at the top, the preferences in a quiet corner. No card. On a phone browser
// the install banner sits below the brand.
export function AuthLayout({ children }) {
  return (
    <Box className={classes.page}>
      <Group justify="space-between" className={classes.top}>
        <BrandMark />
        <Group gap="xs">
          <LanguageMenu />
          <ColorSchemeMenu />
        </Group>
      </Group>
      <InstallBanner />
      <Stack component="main" tabIndex={-1} className={classes.column}>
        {children}
      </Stack>
    </Box>
  );
}
