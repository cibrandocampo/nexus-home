import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from '../../api/client';

const KEY = ['access'];

// What each way to sign in allows, and how many accounts use it.
export const useAccess = () =>
  useQuery({
    queryKey: KEY,
    queryFn: ({ signal }) => api('/settings/access', { signal }),
    meta: { handlesErrors: true },
  });

// Changes one level. The page shows it at once; several in a row are sent in order, and the last
// one asks for what the server kept (what was there before, if it refused).
export function useUpdateAccess() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: KEY,
    scope: { id: 'access' },
    mutationFn: (levels) => api('/settings/access', { method: 'PATCH', body: levels }),
    onMutate: async (levels) => {
      await queryClient.cancelQueries({ queryKey: KEY });
      queryClient.setQueryData(KEY, (old) => ({ ...old, levels: { ...old.levels, ...levels } }));
    },
    onError: () => {},
    onSettled: () => {
      if (queryClient.isMutating({ mutationKey: KEY }) === 1) {
        return queryClient.invalidateQueries({ queryKey: KEY });
      }
    },
  });
}
