import { notifications } from '@mantine/notifications';
import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query';

import i18n from '../i18n';
import { isConnectionProblem } from './client';
import { getConnection, onCheckOk } from './connection';

// Errors nobody handles locally are shown as a notification, translated by their API code. While the
// platform is unreachable the connection layer says it: no toast at all (a polling page would raise one
// every few seconds). A command or a save that hit a short drop says "Connection lost, try again"
// (errors.connection_problem): it may not have reached the platform.
export function notifyError(error) {
  if (getConnection() === 'down') return;
  const key = `errors.${error?.code}`;
  notifications.show({
    color: 'red',
    title: i18n.t('errors.title'),
    message: i18n.exists(key) ? i18n.t(key) : i18n.t('errors.generic'),
  });
}

// After every check that finds the platform reachable: queries that failed on the connection run again
// (their pages never show that failure as their own error, and polls that stop on an error resume);
// coming back from down, every query on screen reloads. A failed query on screen with data is refetched
// (its data stays on screen); one without data, or not on screen, is reset (started again when it is on
// screen). Coming back from down, a first load still hanging from before is reset too: that cancels it
// and starts it again (a refetch would only wait for the old request). A slow request while the
// platform answered (the network scan) is left alone. Commands are never sent again: the user sees the
// fresh state and decides.
export function installRecovery(queryClient) {
  return onCheckOk(({ wasDown }) => {
    const failed = (query) => isConnectionProblem(query.state.error);
    const hung = (query) =>
      wasDown && query.state.data === undefined && query.state.fetchStatus === 'fetching';
    const reset = new Set(
      queryClient.getQueryCache().findAll({
        predicate: (query) =>
          hung(query) || (failed(query) && (query.state.data === undefined || !query.isActive())),
      }),
    );
    queryClient.resetQueries({ predicate: (query) => reset.has(query) });
    queryClient.refetchQueries({
      type: 'active',
      predicate: (query) => !reset.has(query) && (wasDown || failed(query)),
    });
  });
}

export function createQueryClient() {
  return new QueryClient({
    // A query whose page explains its own errors says so with `meta: { handlesErrors: true }`. A
    // query's connection problem is the connection layer's or the recovery's, never a toast.
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (!query.meta?.handlesErrors && !isConnectionProblem(error)) notifyError(error);
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _vars, _ctx, mutation) => {
        if (!mutation.options.onError) notifyError(error);
      },
    }),
    defaultOptions: {
      // 'always': TanStack's default ('online') pauses requests while the browser says offline without
      // calling fetch (the page would keep its last state as current) and replays a paused command
      // when the network returns. Here every request reaches the network and fails if it must.
      queries: { retry: false, refetchOnWindowFocus: false, networkMode: 'always' },
      mutations: { networkMode: 'always' },
    },
  });
}
