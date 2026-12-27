import { Button, Group, Stack, Text, Title } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatAgo } from '../../devices/format';
import { ConfirmDialog } from './ConfirmDialog';
import { ErrorAlert } from './ErrorAlert';
import { fullName } from './fullName';
import { methodOf } from './methodOf';
import { savedMessage } from './savedMessage';
import { useApproveUser, useRejectUser, useWaitingUsers } from './usersApi';
import classes from './WaitingUsers.module.css';

// Who has proved their email and waits for an administrator. Nothing when nobody waits. `onSettled`:
// the request, and the button that had the focus with it, is gone.
export function WaitingUsers({ onSettled }) {
  const { t, i18n } = useTranslation();
  const { data } = useWaitingUsers();
  const approve = useApproveUser();
  const reject = useRejectUser();
  const [rejecting, setRejecting] = useState(null); // { user, trigger }
  const focused = useRef(null); // the last thing in the list that had the focus

  // Another administrator answered it: the next list takes it away, and the focus with it.
  useLayoutEffect(() => {
    if (focused.current?.isConnected !== false) return;
    focused.current = null;
    if (document.activeElement === document.body) onSettled();
  }, [data, onSettled]);

  const settled = (notice) => {
    notifications.show(notice);
    setRejecting(null);
    onSettled();
  };
  const gone = (error) => {
    if (error.code !== 'user_not_found') return false;
    settled({ color: 'red', message: t('users.waiting.alreadySettled') });
    return true;
  };

  const onApprove = (user) => {
    approve.mutate(user.id, {
      onSuccess: (saved) =>
        settled(savedMessage(t, saved, t('users.waiting.approved', { email: user.email }))),
      onError: gone,
    });
  };
  const onReject = ({ id, email }) =>
    reject.mutate(id, {
      onSuccess: () => settled({ color: 'teal', message: t('users.waiting.rejected', { email }) }),
      onError: gone,
    });
  const ask = (user, trigger) => {
    approve.reset();
    reject.reset();
    setRejecting({ user, trigger });
  };
  const cancel = () => {
    const { trigger } = rejecting;
    setRejecting(null);
    setTimeout(() => (trigger.isConnected ? trigger.focus() : onSettled()));
  };

  return (
    <>
      {data?.total > 0 && (
        <Stack component="section" gap="sm" aria-labelledby="users-waiting">
          <Title order={2} size="h3" id="users-waiting">
            {t('users.waiting.title', { count: data.total })}
          </Title>
          <ul className={classes.list} onFocus={(event) => (focused.current = event.target)}>
            {data.items.map((user) => (
              <li key={user.id} className={classes.request}>
                <div className={classes.who}>
                  {fullName(user) && <Text fw={500}>{fullName(user)}</Text>}
                  <Text fw={fullName(user) ? undefined : 500}>{user.email}</Text>
                  <Text size="sm" c="dimmed">
                    {methodOf(t, user)}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {t('users.waiting.asked', {
                      when: formatAgo(user.requested_at, i18n.language),
                    })}
                  </Text>
                </div>
                <Group gap="xs" wrap="nowrap" className={classes.actions}>
                  <Button
                    variant="default"
                    aria-label={t('users.waiting.rejectNamed', { email: user.email })}
                    disabled={approve.isPending}
                    onClick={(event) => ask(user, event.currentTarget)}
                  >
                    {t('users.waiting.reject')}
                  </Button>
                  <Button
                    aria-label={t('users.waiting.approveNamed', { email: user.email })}
                    loading={approve.isPending && approve.variables === user.id}
                    disabled={approve.isPending}
                    onClick={() => onApprove(user)}
                  >
                    {t('users.waiting.approve')}
                  </Button>
                </Group>
                {approve.variables === user.id && approve.error?.code !== 'user_not_found' && (
                  <ErrorAlert error={approve.error} />
                )}
              </li>
            ))}
          </ul>
        </Stack>
      )}
      {rejecting && (
        <ConfirmDialog
          title={t('users.waiting.rejectTitle')}
          message={t('users.waiting.rejectConfirm', { email: rejecting.user.email })}
          confirm={t('users.waiting.reject')}
          mutation={reject}
          onConfirm={() => onReject(rejecting.user)}
          onClose={cancel}
        />
      )}
    </>
  );
}
