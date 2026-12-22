import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  FileInput,
  Group,
  Loader,
  Modal,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  VisuallyHidden,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { notifications } from '@mantine/notifications';
import { RefreshCw, Trash2, Upload } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { isConnectionProblem } from '../api/client';
import { useAuth } from '../auth/useAuth';
import { DeviceErrorAlert } from '../devices/DeviceErrorAlert';
import { formatDateTime } from '../devices/format';
import { useCatalogue, useDeleteFirmware, useSync, useUpload } from '../firmware/firmwareApi';
import { VERSION_PATTERN } from '../firmware/version';

// The device types the platform has drivers for (backend app/devices/drivers.py).
const TYPES = ['garage'];
const MAX_BYTES = 1_048_576; // FIRMWARE_MAX_BYTES' default: the server checks the real limit

function UploadDialog({ onClose }) {
  const { t } = useTranslation();
  const upload = useUpload();
  const form = useForm({
    initialValues: { type: TYPES[0], version: '', file: null },
    validate: {
      version: (value) =>
        VERSION_PATTERN.test(value.trim()) && value.trim().length <= 48
          ? null
          : t('firmware.upload.versionInvalid'),
      file: (file) =>
        !file
          ? t('firmware.upload.fileRequired')
          : !/\.(ota|bin)$/i.test(file.name)
            ? t('firmware.upload.fileType')
            : file.size > MAX_BYTES
              ? t('errors.file_too_large')
              : null,
    },
  });
  const submit = form.onSubmit((values) =>
    upload.mutate(
      { ...values, version: values.version.trim() },
      {
        onSuccess: (saved) => {
          notifications.show({
            color: 'teal',
            message: t('firmware.upload.done', { version: saved.version }),
          });
          onClose();
        },
      },
    ),
  );
  return (
    <Modal
      opened
      onClose={onClose}
      title={t('firmware.upload.title')}
      closeButtonProps={{ 'aria-label': t('common.close') }}
    >
      <form onSubmit={submit} noValidate>
        <Stack>
          <Select
            label={t('firmware.upload.type')}
            data={TYPES.map((type) => ({ value: type, label: t(`firmware.types.${type}`) }))}
            allowDeselect={false}
            {...form.getInputProps('type')}
          />
          <TextInput
            label={t('firmware.version')}
            description={t('firmware.upload.versionHelp')}
            placeholder="2.0.7-bench"
            data-autofocus
            {...form.getInputProps('version')}
          />
          <FileInput
            label={t('firmware.upload.file')}
            description={t('firmware.upload.fileHelp')}
            accept=".ota,.bin"
            clearable
            {...form.getInputProps('file')}
          />
          <DeviceErrorAlert error={upload.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" loading={upload.isPending}>
              {t('firmware.upload.action')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

function DeleteDialog({ file, onClose }) {
  const { t } = useTranslation();
  const remove = useDeleteFirmware();
  return (
    <Modal
      opened
      onClose={onClose}
      title={t('firmware.delete.title', { version: file.version })}
      closeButtonProps={{ 'aria-label': t('common.close') }}
    >
      <Stack>
        <Text>{t('firmware.delete.text')}</Text>
        <DeviceErrorAlert error={remove.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} data-autofocus>
            {t('common.cancel')}
          </Button>
          <Button
            color="red"
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(file.id, {
                onSuccess: () => {
                  notifications.show({
                    color: 'teal',
                    message: t('firmware.delete.done', { version: file.version }),
                  });
                  onClose();
                },
              })
            }
          >
            {t('firmware.delete.action')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function Files({ type, onDelete }) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const catalogue = useCatalogue(type);
  // A connection problem is not the catalogue's answer: the list stays, or it waits.
  if (catalogue.isPending || (!catalogue.data && isConnectionProblem(catalogue.error))) {
    return <Loader aria-label={t('common.loading')} />;
  }
  // The toast says why; "no firmware yet" would be wrong.
  if (catalogue.error && !isConnectionProblem(catalogue.error)) return null;
  const files = catalogue.data?.items ?? [];
  if (files.length === 0) return <Text c="dimmed">{t('firmware.none')}</Text>;
  return (
    <Table verticalSpacing="sm">
      <Table.Thead>
        <Table.Tr>
          <Table.Th>{t('firmware.version')}</Table.Th>
          <Table.Th>{t('firmware.added')}</Table.Th>
          <Table.Th>
            <VisuallyHidden>{t('firmware.actions')}</VisuallyHidden>
          </Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {files.map((file) => (
          <Table.Tr key={file.id}>
            <Table.Td>
              <Stack gap={4}>
                <Group gap="xs">
                  <Text fw={600}>{file.version}</Text>
                  {file.test && (
                    <Badge variant="light" color="red">
                      {t('firmware.test')}
                    </Badge>
                  )}
                  <Badge variant="outline" color="gray">
                    {t(`firmware.sources.${file.source}`)}
                  </Badge>
                </Group>
                <Text size="sm" c="dimmed">
                  {t('firmware.size', { kb: Math.round(file.size / 1024) })}
                  {file.release_url && (
                    <>
                      {' · '}
                      <Anchor href={file.release_url} target="_blank" rel="noreferrer" size="sm">
                        {t('firmware.notes')}
                      </Anchor>
                    </>
                  )}
                </Text>
              </Stack>
            </Table.Td>
            <Table.Td>
              <Text size="sm">
                {formatDateTime(file.published_at ?? file.created_at, i18n.language, user.timezone)}
              </Text>
              {file.uploaded_by && (
                <Text size="sm" c="dimmed">
                  {file.uploaded_by.name ?? t('firmware.unnamed')}
                </Text>
              )}
            </Table.Td>
            <Table.Td ta="right">
              {file.source === 'upload' && (
                <ActionIcon
                  variant="subtle"
                  color="red"
                  size="lg"
                  aria-label={t('firmware.delete.label', { version: file.version })}
                  onClick={() => onDelete(file)}
                >
                  <Trash2 size={18} aria-hidden />
                </ActionIcon>
              )}
            </Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}

export function FirmwarePage() {
  const { t } = useTranslation();
  const sync = useSync();
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState(null);

  const check = () =>
    sync.mutate(undefined, {
      onSuccess: ({ added }) =>
        notifications.show({
          color: 'teal',
          message: added.length
            ? t('firmware.sync.added', { count: added.length })
            : t('firmware.sync.none'),
        }),
    });

  return (
    <Stack>
      <Group justify="space-between" wrap="wrap">
        <Title order={1}>{t('firmware.catalogue')}</Title>
        <Group gap="xs">
          <Button
            variant="default"
            leftSection={<RefreshCw size={16} aria-hidden />}
            loading={sync.isPending}
            onClick={check}
          >
            {t('firmware.sync.action')}
          </Button>
          <Button
            variant="default"
            leftSection={<Upload size={16} aria-hidden />}
            onClick={() => setUploading(true)}
          >
            {t('firmware.upload.title')}
          </Button>
        </Group>
      </Group>
      <Anchor component={Link} to="/devices">
        {t('firmware.backToDevices')}
      </Anchor>
      <Text c="dimmed">{t('firmware.help')}</Text>
      <DeviceErrorAlert error={sync.error} />
      {TYPES.map((type) => (
        <Stack key={type} gap="xs" component="section" aria-label={t(`firmware.types.${type}`)}>
          <Title order={2} size="h3">
            {t(`firmware.types.${type}`)}
          </Title>
          <Files type={type} onDelete={setDeleting} />
        </Stack>
      ))}
      {uploading && <UploadDialog onClose={() => setUploading(false)} />}
      {deleting && <DeleteDialog file={deleting} onClose={() => setDeleting(null)} />}
    </Stack>
  );
}
