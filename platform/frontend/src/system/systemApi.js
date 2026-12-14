import { useQuery } from '@tanstack/react-query';

import { api } from '../api/client';

// The platform's own state (GET /system/status): asked on every visit and every 30 s while open.
export function useSystemStatus() {
  return useQuery({
    queryKey: ['system', 'status'],
    queryFn: () => api('/system/status'),
    refetchInterval: 30_000,
    refetchOnMount: 'always',
  });
}
