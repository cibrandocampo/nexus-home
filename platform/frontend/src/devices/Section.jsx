import { Paper, Stack, Title } from '@mantine/core';

// A titled block of a device page (a landmark named by its title).
export function Section({ title, children }) {
  return (
    <Paper withBorder p="md" radius="md" component="section" aria-label={title}>
      <Stack gap="sm">
        <Title order={2} size="h3">
          {title}
        </Title>
        {children}
      </Stack>
    </Paper>
  );
}
