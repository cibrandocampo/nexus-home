import { Paper, Stack, Title } from '@mantine/core';

// A titled block of a device page (a landmark named by its title). `id` lets links jump to it;
// `danger` marks the block whose actions interrupt the device, `highlight` the one that asks for something.
export function Section({ title, id, danger = false, highlight = false, children }) {
  const border = danger ? 'var(--mantine-color-error)' : highlight ? '#fcd34d' : undefined;
  return (
    <Paper
      withBorder
      p="md"
      radius="md"
      component="section"
      aria-label={title}
      id={id}
      data-danger={danger || undefined}
      style={border && { borderColor: border, borderWidth: highlight ? 2 : undefined }}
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
