import { act, renderHook, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { createQueryClient } from '../api/queryClient';
import { Providers } from '../Providers';
import { garageState, makeDevice, page } from '../test/devices';
import { server } from '../test/server';
import { useCommand } from './devicesApi';

describe('useCommand', () => {
  it('writes the answered state, fresh, into the device and the list caches', async () => {
    const device = makeDevice({ state_age_s: 40 });
    const other = makeDevice({ id: 2, state_age_s: 40 });
    const state = garageState({ rev: 4, light: { state: 'on' } });
    server.use(
      http.post('/api/devices/1/entities/light/on', () =>
        HttpResponse.json({ result: 'ok', state, state_age_s: 0 }),
      ),
    );
    const queryClient = createQueryClient();
    queryClient.setQueryData(['devices', 'detail', '1'], device);
    queryClient.setQueryData(['devices', 'list'], page([device, other]));
    const { result } = renderHook(() => useCommand(device), {
      wrapper: ({ children }) => (
        <Providers queryClient={queryClient} env="test">
          {children}
        </Providers>
      ),
    });

    await act(() => result.current.mutateAsync({ entity: 'light', command: 'on' }));

    await waitFor(() =>
      expect(queryClient.getQueryData(['devices', 'detail', '1'])).toMatchObject({
        state,
        state_age_s: 0,
      }),
    );
    const [first, second] = queryClient.getQueryData(['devices', 'list']).items;
    expect(first).toMatchObject({ state, state_age_s: 0 });
    expect(second.state_age_s).toBe(40);
  });

  it('leaves caches that were never loaded empty', async () => {
    const device = makeDevice();
    server.use(
      http.post('/api/devices/1/entities/light/off', () =>
        HttpResponse.json({ result: 'ok', state: garageState(), state_age_s: 0 }),
      ),
    );
    const queryClient = createQueryClient();
    const { result } = renderHook(() => useCommand(device), {
      wrapper: ({ children }) => (
        <Providers queryClient={queryClient} env="test">
          {children}
        </Providers>
      ),
    });

    await act(() => result.current.mutateAsync({ entity: 'light', command: 'off' }));

    expect(queryClient.getQueryData(['devices', 'detail', '1'])).toBeUndefined();
    expect(queryClient.getQueryData(['devices', 'list'])).toBeUndefined();
  });
});
