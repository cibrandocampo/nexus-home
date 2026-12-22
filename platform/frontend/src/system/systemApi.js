import { useQuery } from '@tanstack/react-query';

import { api } from '../api/client';

// The platform's own state (GET /system/status): asked on every visit and every 30 s while open.
// The page shows a failure itself (no toast) and stops asking until the next visit.
export function useSystemStatus() {
  return useQuery({
    queryKey: ['system', 'status'],
    queryFn: ({ signal }) => api('/system/status', { signal }),
    refetchInterval: (query) => (query.state.error ? false : 30_000),
    refetchOnMount: 'always',
    meta: { handlesErrors: true },
  });
}
