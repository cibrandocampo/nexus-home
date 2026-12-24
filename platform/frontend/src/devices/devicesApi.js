import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '../api/client';

// The platform polls the boards every 2 s; the pages read the stored state at the same pace while
// they are visible (TanStack Query pauses the interval in a background tab).
export const REFRESH_MS = 2000;

export function useDevices() {
  return useQuery({
    queryKey: ['devices', 'list'],
    queryFn: ({ signal }) => api('/devices?size=100', { signal }),
    refetchInterval: REFRESH_MS,
  });
}

export function useDevice(id, options = {}) {
  return useQuery({
    ...options,
    queryKey: ['devices', 'detail', String(id)],
    queryFn: ({ signal }) => api(`/devices/${id}`, { signal }),
    // The page says "Device not found" itself, and stops asking.
    refetchInterval: (query) => (query.state.error ? false : REFRESH_MS),
    meta: { handlesErrors: true },
  });
}

// A command answers the new state: written into both caches at once, so the page does not wait for
// the next refresh. Errors without a local handler are shown as a toast by the query client.
// (`onError` here takes the toast's place).
export function useCommand(device, { onError } = {}) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ entity, command, body }) =>
      api(`/devices/${device.id}/entities/${entity}/${command}`, { method: 'POST', body }),
    onError,
    // The board just answered: its state is fresh (state_age_s 0) in both caches.
    onSuccess: ({ state }) => {
      const fresh = { state, state_age_s: 0 };
      queryClient.setQueryData(['devices', 'detail', String(device.id)], (old) =>
        old ? { ...old, ...fresh } : old,
      );
      queryClient.setQueryData(['devices', 'list'], (old) =>
        old
          ? { ...old, items: old.items.map((d) => (d.id === device.id ? { ...d, ...fresh } : d)) }
          : old,
      );
    },
  });
}

// A device as the platform stored it, written into both caches.
function store(queryClient, device) {
  queryClient.setQueryData(['devices', 'detail', String(device.id)], device);
  queryClient.setQueryData(['devices', 'list'], (old) =>
    old ? { ...old, items: old.items.map((d) => (d.id === device.id ? device : d)) } : old,
  );
}

// "Refresh": the platform reads the board now (POST /devices/{id}/refresh) and answers the device.
export function useRefresh(device) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api(`/devices/${device.id}/refresh`, { method: 'POST' }),
    onSuccess: (fresh) => store(queryClient, fresh),
  });
}

// "Refresh all": one request per device, in parallel; the answer counts how many were read.
export function useRefreshAll(devices) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const results = await Promise.allSettled(
        devices.map((d) => api(`/devices/${d.id}/refresh`, { method: 'POST' })),
      );
      const fresh = results.filter((r) => r.status === 'fulfilled').map((r) => r.value);
      fresh.forEach((device) => store(queryClient, device));
      return { updated: fresh.length, total: devices.length };
    },
  });
}

// Admins: point a board's pushes at this platform although another one receives them
// (POST /devices/{id}/push/take-over answers the device).
export function useTakeOver(device) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api(`/devices/${device.id}/push/take-over`, { method: 'POST' }),
    onSuccess: (fresh) => store(queryClient, fresh),
    onError: () => {}, // the dialog shows it (no toast)
  });
}
