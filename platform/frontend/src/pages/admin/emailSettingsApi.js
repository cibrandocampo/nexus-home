import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '../../api/client';

const PATH = '/settings/email';
const KEY = ['settings', 'email'];

// The mail server (admins only). The section shows a failure itself.
export function useEmailSettings() {
  return useQuery({
    queryKey: KEY,
    queryFn: ({ signal }) => api(PATH, { signal }),
    refetchOnMount: 'always',
    meta: { handlesErrors: true },
  });
}

export function useSaveEmailSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body) => api(PATH, { method: 'PUT', body }),
    onSuccess: (saved) => queryClient.setQueryData(KEY, saved),
    onError: () => {}, // shown by the form
  });
}

// Sends an email to the signed-in admin with these values; nothing is saved. Up to 20 s.
export function useTestEmailSettings() {
  return useMutation({
    mutationFn: (body) => api(`${PATH}/test`, { method: 'POST', body }),
    onError: () => {},
  });
}
