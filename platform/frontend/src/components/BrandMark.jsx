import { Group, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import classes from './BrandMark.module.css';
import { Logo } from './Logo';

// The app's mark: the logo (the installed app's icon, its amber dot the one amber element in the
// interface) with the app's name beside it.
export function BrandMark() {
  const { t } = useTranslation();

  return (
    <Group gap={10} wrap="nowrap">
      <Logo size={28} className={classes.mark} />
      <Text component="span" fw={650} fz="md" className={classes.name}>
        {t('app.name')}
      </Text>
    </Group>
  );
}
