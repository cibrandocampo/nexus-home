import { Paper, Stack, Title } from '@mantine/core';

// A titled block of a device page (a landmark named by its title). `id` lets links jump to it;
// `danger` marks the block whose actions interrupt the device.
export function Section({ title, id, danger = false, children }) {
  return (
    <Paper
      withBorder
      p="md"
      radius="md"
      component="section"
      aria-label={title}
      id={id}
      data-danger={danger || undefined}
      style={danger ? { borderColor: 'var(--mantine-color-error)' } : undefined}
    >
      <Stack gap="sm">
        <Title order={2} size="h3">
          {title}
        </Title>
        {children}
      </Stack>
    </Paper>
  );
}
