import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '../../api/client';

const PATH = '/settings/devices';
const KEY = ['settings', 'devices'];

// The networks to scan and the address for the boards (admins only). While a board has not proved a
// new address yet, asked every 2 s; the rows show a failure themselves.
export function useNetworkSettings() {
  return useQuery({
    queryKey: KEY,
    queryFn: ({ signal }) => api(PATH, { signal }),
    refetchOnMount: 'always',
    refetchInterval: ({ state }) => {
      const waiting = state.data?.boards.some((board) => board.status === 'checking');
      return waiting && !state.error ? 2_000 : 30_000;
    },
    meta: { handlesErrors: true },
  });
}

// `body` carries only the field that was edited.
export function useSaveNetworkSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body) => api(PATH, { method: 'PATCH', body }),
    onSuccess: (saved) => {
      queryClient.setQueryData(KEY, saved);
      queryClient.invalidateQueries({ queryKey: ['system'] });
      queryClient.invalidateQueries({ queryKey: ['devices', 'scan-ranges'] });
    },
    onError: () => {}, // shown by the dialogs
  });
}
