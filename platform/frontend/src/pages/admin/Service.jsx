import { ActionIcon, Text } from '@mantine/core';
import { Pencil } from 'lucide-react';

import classes from './Service.module.css';

// One thing the platform works with: its name, its value below and, once it is known, a pencil.
export function Service({ name, onEdit, editLabel, children }) {
  return (
    <li className={classes.service}>
      <div className={classes.text}>
        <Text fw={600}>{name}</Text>
        {children}
      </div>
      {onEdit && (
        <ActionIcon variant="subtle" size={44} mr={-13} aria-label={editLabel} onClick={onEdit}>
          <Pencil size={18} aria-hidden />
        </ActionIcon>
      )}
    </li>
  );
}

export function Value({ problem = false, children }) {
  return (
    <Text size="sm" c={problem ? 'var(--mantine-color-error)' : 'dimmed'} className={classes.value}>
      {children}
    </Text>
  );
}
