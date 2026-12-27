import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '../../api/client';

export const PAGE_SIZE = 20;
// The accounts of the table: the people waiting are a list of their own, above it.
export const SETTLED = ['active', 'unfinished', 'deactivated'];

export function useUsers({ q, role, state, page }) {
  const params = new URLSearchParams({ page: String(page), size: String(PAGE_SIZE) });
  if (q) params.set('q', q);
  if (role) params.set('role', role);
  for (const value of state ? [state] : SETTLED) params.append('state', value);
  return useQuery({
    queryKey: ['users', 'table', q, role, state, page],
    queryFn: ({ signal }) => api(`/users?${params}`, { signal }),
    placeholderData: (previous) => previous,
  });
}

// Who waits to be let in, the oldest request first. Asked now and then while the app is open, for
// the mark on the Settings tab: a failure of it is not worth a message.
export function useWaitingUsers({ enabled = true } = {}) {
  return useQuery({
    queryKey: ['users', 'waiting'],
    queryFn: ({ signal }) => api('/users?state=waiting&size=100', { signal }),
    enabled,
    staleTime: 10_000,
    refetchInterval: 60_000,
    meta: { handlesErrors: true },
  });
}

// Mutations refresh the lists, also when they fail: somebody else may have been there first. Their
// errors are shown by whoever started them.
function useUserMutation(request) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: request,
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
    onError: () => {},
  });
}

const action = (name) => (id) => api(`/users/${id}/${name}`, { method: 'POST' });

export const useCreateUser = () =>
  useUserMutation((body) => api('/users', { method: 'POST', body }));
export const useUpdateUser = () =>
  useUserMutation(({ id, ...body }) => api(`/users/${id}`, { method: 'PATCH', body }));
export const useDeleteUser = () =>
  useUserMutation((id) => api(`/users/${id}`, { method: 'DELETE' }));
export const useApproveUser = () => useUserMutation(action('approve'));
export const useRejectUser = () => useUserMutation(action('reject'));
export const useSendLink = () => useUserMutation(action('send-link'));
