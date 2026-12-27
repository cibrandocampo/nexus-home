import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Group,
  Menu,
  Pagination,
  Popover,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  VisuallyHidden,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import { Ellipsis, ListFilter, Mail, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { useAuth } from '../auth/useAuth';
import { ConfirmDialog } from './admin/ConfirmDialog';
import { errorText } from './admin/errorText';
import { fullName } from './admin/fullName';
import { methodOf } from './admin/methodOf';
import { savedMessage } from './admin/savedMessage';
import { UserFormDialog } from './admin/UserDialogs';
import {
  PAGE_SIZE,
  SETTLED,
  useCreateUser,
  useDeleteUser,
  useSendLink,
  useUpdateUser,
  useUsers,
} from './admin/usersApi';
import { WaitingUsers } from './admin/WaitingUsers';
import classes from './UsersPage.module.css';

// Role and status filters: used now and then, so they open from one button that counts the active ones.
function Filters({ role, state, onRole, onState }) {
  const { t } = useTranslation();
  const count = [role, state].filter(Boolean).length;
  // Inside the popover: a dropdown in a portal would count as a click outside and close it.
  const inline = { withinPortal: false };

  return (
    <Popover position="bottom-start" shadow="md" trapFocus>
      <Popover.Target>
        <Button variant="default" leftSection={<ListFilter size={16} aria-hidden />}>
          {count ? t('users.filters.active', { count }) : t('users.filters.open')}
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap="sm" w={220}>
          <Select
            label={t('users.role')}
            placeholder={t('users.all')}
            data={['user', 'admin'].map((value) => ({ value, label: t(`roles.${value}`) }))}
            value={role}
            onChange={onRole}
            clearable
            comboboxProps={inline}
          />
          <Select
            label={t('users.status')}
            placeholder={t('users.all')}
            data={SETTLED.map((value) => ({ value, label: t(`users.state.${value}`) }))}
            value={state}
            onChange={onState}
            clearable
            comboboxProps={inline}
          />
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

export function UsersPage() {
  const { t } = useTranslation();
  const { user: me } = useAuth();
  const [search, setSearch] = useState('');
  const [q] = useDebouncedValue(search.trim(), 300);
  const [role, setRole] = useState(null);
  const [state, setState] = useState(null);
  const [page, setPage] = useState(1);
  const [dialog, setDialog] = useState(null); // { kind: 'create'|'edit'|'delete', user }

  const users = useUsers({ q, role, state, page });
  const create = useCreateUser();
  const update = useUpdateUser();
  const sendLink = useSendLink();
  const remove = useDeleteUser();

  // Dialogs mount on open, so Mantine cannot return focus itself: put it back on the control that
  // opened the dialog (the row's actions menu, or "New user"), or on "New user" when that row is gone
  // (WCAG 2.4.3).
  const trigger = useRef(null);
  const createButton = useRef(null);
  const rowMenu = useRef(null);
  const title = useRef(null);
  const open = (kind, user) => {
    for (const mutation of [create, update, remove]) mutation.reset();
    trigger.current = kind === 'create' ? createButton.current : rowMenu.current;
    setDialog({ kind, user });
  };
  const focusTitle = useCallback(() => title.current.focus(), []);
  const close = () => {
    const target = trigger.current;
    setDialog(null);
    setTimeout(() => (target?.isConnected ? target : createButton.current)?.focus());
  };
  const done = (notice) => {
    notifications.show(notice);
    close();
  };
  const onCreate = (body) =>
    create.mutate(body, {
      onSuccess: (saved) => done(savedMessage(t, saved, t('users.create.done'))),
    });
  const onUpdate = (changes) =>
    update.mutate(
      { id: dialog.user.id, ...changes },
      { onSuccess: (saved) => done(savedMessage(t, saved, t('users.edit.saved'))) },
    );
  const onDelete = ({ id, email }) =>
    remove.mutate(id, {
      onSuccess: () => done({ color: 'teal', message: t('users.delete.done', { email }) }),
    });
  const onSendLink = ({ id, email }) =>
    sendLink.mutate(id, {
      onSuccess: () =>
        notifications.show({ color: 'teal', message: t('users.link.sent', { email }) }),
      onError: (error) => notifications.show({ color: 'red', message: errorText(t, error) }),
    });

  const filters = (change) => (value) => {
    change(value);
    setPage(1);
  };

  const data = users.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-end">
        <Title order={1} tabIndex={-1} ref={title} style={{ outline: 'none' }}>
          {t('users.title')}
        </Title>
        <Button
          ref={createButton}
          leftSection={<Plus size={16} aria-hidden />}
          onClick={() => open('create')}
        >
          {t('users.create.open')}
        </Button>
      </Group>
      <Anchor component={Link} to="/settings">
        {t('users.backToSettings')}
      </Anchor>

      <WaitingUsers onSettled={focusTitle} />

      <Group gap="xs" wrap="nowrap">
        <TextInput
          aria-label={t('users.search')}
          placeholder={t('users.search')}
          leftSection={<Search size={16} aria-hidden />}
          value={search}
          onChange={(event) => {
            setSearch(event.currentTarget.value);
            setPage(1);
          }}
          className={classes.search}
        />
        <Filters role={role} state={state} onRole={filters(setRole)} onState={filters(setState)} />
      </Group>

      {data && data.items.length === 0 ? (
        <Text c="dimmed">{t('users.empty')}</Text>
      ) : (
        <Table verticalSpacing="sm" highlightOnHover className={classes.table}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('users.name')}</Table.Th>
              <Table.Th className={classes.role}>{t('users.role')}</Table.Th>
              <Table.Th className={classes.actions}>
                <VisuallyHidden>{t('users.actions')}</VisuallyHidden>
              </Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data?.items.map((user) => (
              <Table.Tr key={user.id}>
                <Table.Td className={classes.who}>
                  <Text fw={500}>{fullName(user) || '—'}</Text>
                  <Text size="sm" c="dimmed">
                    {user.email}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {methodOf(t, user)}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Group gap="xs" className={classes.badges}>
                    <Badge variant="light" color={user.role === 'admin' ? 'slate' : 'gray'}>
                      {t(`roles.${user.role}`)}
                    </Badge>
                    {user.state !== 'active' && (
                      <Badge variant="outline" color="gray">
                        {t(`users.state.${user.state}`)}
                      </Badge>
                    )}
                  </Group>
                </Table.Td>
                <Table.Td className={classes.actions}>
                  <Menu position="bottom-end">
                    <Menu.Target>
                      <ActionIcon
                        variant="subtle"
                        size="lg"
                        aria-label={t('users.actionsFor', { email: user.email })}
                        onClick={(event) => (rowMenu.current = event.currentTarget)}
                      >
                        <Ellipsis size={18} aria-hidden />
                      </ActionIcon>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item
                        leftSection={<Pencil size={16} aria-hidden />}
                        onClick={() => open('edit', user)}
                      >
                        {t('users.edit.title')}
                      </Menu.Item>
                      {/* Your own account is managed from the profile. */}
                      {user.id !== me.id && (
                        <>
                          {user.auth_method === 'password' && user.state !== 'deactivated' && (
                            <Menu.Item
                              leftSection={<Mail size={16} aria-hidden />}
                              onClick={() => onSendLink(user)}
                            >
                              {t('users.link.send')}
                            </Menu.Item>
                          )}
                          <Menu.Divider />
                          <Menu.Item
                            color="var(--mantine-color-error)"
                            leftSection={<Trash2 size={16} aria-hidden />}
                            onClick={() => open('delete', user)}
                          >
                            {t('users.delete.title')}
                          </Menu.Item>
                        </>
                      )}
                    </Menu.Dropdown>
                  </Menu>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}

      {pages > 1 && (
        <Pagination
          total={pages}
          value={page}
          onChange={setPage}
          getControlProps={(control) => ({ 'aria-label': t(`users.pagination.${control}`) })}
          withEdges={false}
        />
      )}

      {dialog?.kind === 'create' && (
        <UserFormDialog mutation={create} onSave={onCreate} onClose={close} />
      )}
      {dialog?.kind === 'edit' && (
        <UserFormDialog user={dialog.user} mutation={update} onSave={onUpdate} onClose={close} />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmDialog
          title={t('users.delete.title')}
          message={t('users.delete.confirm', { email: dialog.user.email })}
          confirm={t('users.delete.submit')}
          mutation={remove}
          onConfirm={() => onDelete(dialog.user)}
          onClose={close}
        />
      )}
    </Stack>
  );
}
