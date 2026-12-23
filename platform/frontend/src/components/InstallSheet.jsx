import { Drawer, Text } from '@mantine/core';
import { Check, Download, EllipsisVertical, Share, SquarePlus } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import classes from './InstallSheet.module.css';

// The steps to install from a browser that has no install dialog (iOS, Firefox, Chrome before it
// offers one): a bottom sheet, numbered steps with the icon of the control to tap (nudge's sheet). The iOS
// steps are worded for iOS 26 and any iOS browser: Share may be under "⋯", the web-app switch stays on.
const STEPS = {
  ios: {
    title: 'install.sheet.titleIos',
    steps: [
      [Share, 'install.sheet.ios1'],
      [SquarePlus, 'install.sheet.ios2'],
      [Check, 'install.sheet.ios3'],
    ],
    note: 'install.sheet.iosNote',
  },
  'android-chromium': {
    title: 'install.sheet.title',
    steps: [
      [EllipsisVertical, 'install.sheet.menu'],
      [Download, 'install.sheet.android2'],
      [Check, 'install.sheet.confirm'],
    ],
  },
  'firefox-android': {
    title: 'install.sheet.title',
    steps: [
      [EllipsisVertical, 'install.sheet.menu'],
      [Download, 'install.sheet.firefox2'],
      [Check, 'install.sheet.confirm'],
    ],
  },
  other: {
    title: 'install.sheet.title',
    steps: [
      [EllipsisVertical, 'install.sheet.menuOther'],
      [Download, 'install.sheet.other2'],
      [Check, 'install.sheet.confirm'],
    ],
  },
};

export function InstallSheet({ platform, opened, onClose }) {
  const { t } = useTranslation();
  const variant = STEPS[platform] ?? STEPS.other;

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="bottom"
      title={t(variant.title)}
      closeButtonProps={{ 'aria-label': t('common.close') }}
      classNames={{ content: classes.content, body: classes.body, header: classes.header }}
    >
      <Text c="dimmed" size="sm" mb="md">
        {t('install.sheet.subtitle')}
      </Text>
      <ol className={classes.steps}>
        {variant.steps.map(([Icon, key], index) => (
          <li key={key} className={classes.step}>
            <span className={classes.number} aria-hidden>
              {index + 1}
            </span>
            <Icon size={18} className={classes.stepIcon} aria-hidden />
            <span className={classes.label}>{t(key)}</span>
          </li>
        ))}
      </ol>
      {variant.note && (
        <Text size="sm" c="dimmed" mt="md">
          {t(variant.note)}
        </Text>
      )}
    </Drawer>
  );
}
