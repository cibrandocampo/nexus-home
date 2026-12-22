import { notifications } from '@mantine/notifications';
import { onlineManager, QueryObserver } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { server } from '../test/server';
import { ApiError } from './client';
import { getConnection, suspect } from './connection';
import { createQueryClient, installRecovery, notifyError } from './queryClient';

describe('error notifications', () => {
  it('translates a known API error code', () => {
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');

    notifyError(new ApiError(429, 'rate_limited', 'Too many'));

    expect(show).toHaveBeenCalledWith(
      expect.objectContaining({
        message: 'Too many attempts. Please wait a moment and try again.',
      }),
    );
    show.mockRestore();
  });

  it('uses a generic message for unknown codes', () => {
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');

    notifyError(new ApiError(500, 'something_odd', 'odd'));

    expect(show).toHaveBeenCalledWith(
      expect.objectContaining({ message: 'Unexpected error. Please try again.' }),
    );
    show.mockRestore();
  });

  it('notifies failed queries and unhandled mutation errors only', async () => {
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');
    const client = createQueryClient();
    const fail = () => Promise.reject(new ApiError(500, 'x', 'x'));

    await client.fetchQuery({ queryKey: ['q'], queryFn: fail }).catch(() => {});
    await client
      .getMutationCache()
      .build(client, { mutationFn: fail })
      .execute()
      .catch(() => {});
    await client
      .getMutationCache()
      .build(client, { mutationFn: fail, onError: () => {} })
      .execute()
      .catch(() => {});

    expect(show).toHaveBeenCalledTimes(2);
    show.mockRestore();
  });
});

describe('connection problems', () => {
  const lost = () => new ApiError(0, 'connection_problem', 'Failed to fetch');

  afterEach(() => {
    onlineManager.setOnline(true);
    vi.restoreAllMocks();
  });

  it('never shows a toast for a query that hit a connection problem', async () => {
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');
    const client = createQueryClient();

    await client
      .fetchQuery({ queryKey: ['q'], queryFn: () => Promise.reject(lost()) })
      .catch(() => {});

    expect(show).not.toHaveBeenCalled();
  });

  it('says "connection lost" for a command that hit a short drop', async () => {
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');
    const client = createQueryClient();

    await client
      .getMutationCache()
      .build(client, { mutationFn: () => Promise.reject(lost()) })
      .execute()
      .catch(() => {});

    expect(show).toHaveBeenCalledWith(
      expect.objectContaining({ message: 'Connection lost. Please try again.' }),
    );
  });

  it('shows no toast at all while the platform is down', async () => {
    server.use(http.get('/api/health', () => HttpResponse.json({}, { status: 503 })));
    await suspect();
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');
    const client = createQueryClient();

    // A polling page during a database outage: its queries answer a JSON 500.
    await client
      .fetchQuery({
        queryKey: ['q'],
        queryFn: () => Promise.reject(new ApiError(500, 'internal_error', 'x')),
      })
      .catch(() => {});
    notifyError(lost());

    expect(show).not.toHaveBeenCalled();
  });

  it('keeps the toast of the app own 502s', async () => {
    const show = vi.spyOn(notifications, 'show').mockImplementation(() => '');
    const client = createQueryClient();

    await client
      .getMutationCache()
      .build(client, {
        mutationFn: () => Promise.reject(new ApiError(502, 'device_unreachable', 'x')),
      })
      .execute()
      .catch(() => {});

    expect(show).toHaveBeenCalledTimes(1);
  });

  it('sends queries and commands to the network even when the browser says offline', async () => {
    const client = createQueryClient();
    const queryFn = vi.fn().mockRejectedValue(lost());
    const mutationFn = vi.fn().mockRejectedValue(lost());
    onlineManager.setOnline(false);

    await client.fetchQuery({ queryKey: ['q'], queryFn }).catch(() => {});
    await client
      .getMutationCache()
      .build(client, { mutationFn })
      .execute()
      .catch(() => {});
    onlineManager.setOnline(true);
    await client.resumePausedMutations();

    expect(queryFn).toHaveBeenCalledTimes(1);
    expect(mutationFn).toHaveBeenCalledTimes(1); // tried at once, never replayed
  });

  describe('recovery', () => {
    function setup() {
      const client = createQueryClient();
      const uninstall = installRecovery(client);
      return { client, uninstall };
    }

    function watch(client, options) {
      const observer = new QueryObserver(client, { ...options });
      const unsubscribe = observer.subscribe(() => {});
      return { observer, unsubscribe };
    }

    it('after a short drop, runs a failed query again and keeps its data on screen', async () => {
      const { client, uninstall } = setup();
      let calls = 0;
      const queryFn = vi.fn(() => {
        calls += 1;
        return calls === 2 ? Promise.reject(lost()) : Promise.resolve({ n: calls });
      });
      const { observer, unsubscribe } = watch(client, { queryKey: ['device'], queryFn });
      await vi.waitFor(() => expect(observer.getCurrentResult().data).toEqual({ n: 1 }));
      await observer.refetch();
      expect(observer.getCurrentResult().error).toMatchObject({ code: 'connection_problem' });
      expect(observer.getCurrentResult().data).toEqual({ n: 1 });

      await suspect(); // health answers 200 (test server): the platform is fine

      await vi.waitFor(() => expect(observer.getCurrentResult().data).toEqual({ n: 3 }));
      expect(observer.getCurrentResult().error).toBeNull();
      unsubscribe();
      uninstall();
    });

    it('after a short drop, resets a failed query that had no data, and leaves the others', async () => {
      const { client, uninstall } = setup();
      let calls = 0;
      const failing = vi.fn(() => {
        calls += 1;
        return calls === 1 ? Promise.reject(lost()) : Promise.resolve('fresh');
      });
      const other = vi.fn().mockResolvedValue('other');
      const failed = watch(client, { queryKey: ['failed'], queryFn: failing });
      const fine = watch(client, { queryKey: ['fine'], queryFn: other });
      await vi.waitFor(() => expect(failed.observer.getCurrentResult().error).not.toBeNull());
      await vi.waitFor(() => expect(fine.observer.getCurrentResult().data).toBe('other'));

      await suspect();

      await vi.waitFor(() => expect(failed.observer.getCurrentResult().data).toBe('fresh'));
      expect(other).toHaveBeenCalledTimes(1);
      failed.unsubscribe();
      fine.unsubscribe();
      uninstall();
    });

    it('coming back from down, reloads every query on screen and restarts a hung first load', async () => {
      server.use(http.get('/api/health', () => HttpResponse.error()));
      const { client, uninstall } = setup();
      const other = vi.fn().mockResolvedValue('other');
      let attempts = 0;
      const hanging = vi.fn(({ signal }) => {
        attempts += 1;
        if (attempts > 1) return Promise.resolve('loaded');
        return new Promise((_resolve, reject) =>
          signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError'))),
        );
      });
      const fine = watch(client, { queryKey: ['fine'], queryFn: other });
      const hung = watch(client, { queryKey: ['hung'], queryFn: hanging });
      await vi.waitFor(() => expect(fine.observer.getCurrentResult().data).toBe('other'));
      await suspect();
      expect(getConnection()).toBe('down');

      server.use(http.get('/api/health', () => HttpResponse.json({ status: 'ok' })));
      await suspect();

      await vi.waitFor(() => expect(hung.observer.getCurrentResult().data).toBe('loaded'));
      await vi.waitFor(() => expect(other).toHaveBeenCalledTimes(2));
      fine.unsubscribe();
      hung.unsubscribe();
      uninstall();
    });

    it('after a short drop, leaves a slow request alone', async () => {
      const { client, uninstall } = setup();
      const slow = vi.fn(
        ({ signal }) =>
          new Promise((resolve, reject) => {
            setTimeout(() => resolve('scan'), 100);
            signal.addEventListener('abort', () =>
              reject(new DOMException('aborted', 'AbortError')),
            );
          }),
      );
      const { observer, unsubscribe } = watch(client, { queryKey: ['scan'], queryFn: slow });

      await suspect();

      await vi.waitFor(() => expect(observer.getCurrentResult().data).toBe('scan'));
      expect(slow).toHaveBeenCalledTimes(1);
      unsubscribe();
      uninstall();
    });

    it('stops once uninstalled', async () => {
      const { client, uninstall } = setup();
      const refetch = vi.spyOn(client, 'refetchQueries');
      uninstall();

      await suspect();

      expect(refetch).not.toHaveBeenCalled();
    });
  });
});
