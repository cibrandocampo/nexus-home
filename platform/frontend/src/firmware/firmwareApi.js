import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '../api/client';
import { REFRESH_MS } from '../devices/devicesApi';

// A device's firmware, shaped like Home Assistant's `update` entity. While an update runs the page
// asks every 2 s (the board flashes and restarts in about a minute); otherwise once a minute is
// plenty: releases arrive from GitHub every few hours.
export function useDeviceFirmware(id, { enabled = true } = {}) {
  return useQuery({
    queryKey: ['firmware', 'device', String(id)],
    queryFn: ({ signal }) => api(`/devices/${id}/firmware`, { signal }),
    enabled,
    staleTime: 30_000,
    refetchInterval: (query) =>
      query.state.error ? false : query.state.data?.in_progress ? REFRESH_MS : 60_000,
    meta: { handlesErrors: true },
  });
}

export function useCatalogue(type) {
  return useQuery({
    queryKey: ['firmware', 'catalogue', type ?? 'all'],
    queryFn: ({ signal }) =>
      api(type ? `/firmware?type=${encodeURIComponent(type)}` : '/firmware', { signal }),
  });
}

// Errors are shown by the dialog or section that started them (no toast).
function useFirmwareMutation(request) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: request,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['firmware'] }),
    onError: () => {},
  });
}

export const useInstall = (id) =>
  useFirmwareMutation((body) => api(`/devices/${id}/firmware`, { method: 'POST', body }));
export const useSync = () => useFirmwareMutation(() => api('/firmware/sync', { method: 'POST' }));
export const useUpload = () =>
  useFirmwareMutation(({ type, version, file }) => {
    const body = new FormData();
    body.append('type', type);
    body.append('version', version);
    body.append('file', file);
    return api('/firmware/upload', { method: 'POST', body });
  });
export const useDeleteFirmware = () =>
  useFirmwareMutation((id) => api(`/firmware/${id}`, { method: 'DELETE' }));
