import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  getConnection,
  HEALTH_TIMEOUT_MS,
  onCheckOk,
  RETRY_MS,
  subscribeConnection,
  suspect,
} from './connection';

// fetch stubbed: the health answers are scripted, one per call (the last one repeats).
function healthAnswers(...answers) {
  const calls = [];
  const fetchMock = vi.fn((url, init) => {
    calls.push(url);
    const answer = answers[Math.min(calls.length - 1, answers.length - 1)];
    if (answer === 'hang') {
      return new Promise((_resolve, reject) =>
        init.signal.addEventListener('abort', () =>
          reject(new DOMException('aborted', 'AbortError')),
        ),
      );
    }
    if (answer === 'reject') return Promise.reject(new TypeError('Failed to fetch'));
    return Promise.resolve(new Response('{}', { status: answer }));
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('connection store', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('stays ok when the health check answers 200 and runs the recovery', async () => {
    const fetchMock = healthAnswers(200);
    const recovered = vi.fn();
    onCheckOk(recovered);

    await expect(suspect()).resolves.toBe('ok');

    expect(getConnection()).toBe('ok');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/health',
      expect.objectContaining({ cache: 'no-store' }),
    );
    expect(recovered).toHaveBeenCalledWith({ wasDown: false });
  });

  it.each([
    ['rejected', 'reject'],
    ['503 database_unavailable', 503],
    ['502 from the proxy', 502],
    ['404', 404],
  ])('goes down when the health check is %s', async (_name, answer) => {
    healthAnswers(answer);
    const recovered = vi.fn();
    onCheckOk(recovered);

    await expect(suspect()).resolves.toBe('down');

    expect(getConnection()).toBe('down');
    expect(recovered).not.toHaveBeenCalled();
  });

  it('goes down when the health check takes longer than its timeout', async () => {
    healthAnswers('hang');

    const result = suspect();
    await vi.advanceTimersByTimeAsync(HEALTH_TIMEOUT_MS);

    await expect(result).resolves.toBe('down');
  });

  it('makes one check for suspicions that arrive while it runs', async () => {
    const fetchMock = healthAnswers('hang');

    const first = suspect();
    const second = suspect();
    expect(second).toBe(first);
    await vi.advanceTimersByTimeAsync(HEALTH_TIMEOUT_MS);
    await first;

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('while down, asks again every 2 s and comes back on a 200', async () => {
    const fetchMock = healthAnswers('reject', 503, 200);
    const recovered = vi.fn();
    onCheckOk(recovered);
    const listener = vi.fn();
    const unsubscribe = subscribeConnection(listener);

    await suspect();
    expect(getConnection()).toBe('down');
    await vi.advanceTimersByTimeAsync(RETRY_MS - 1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(getConnection()).toBe('down'); // a 503 is not back
    await vi.advanceTimersByTimeAsync(RETRY_MS);

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(getConnection()).toBe('ok');
    expect(recovered).toHaveBeenCalledWith({ wasDown: true });
    expect(listener).toHaveBeenCalledTimes(2); // down, then ok
    await vi.advanceTimersByTimeAsync(RETRY_MS * 3);
    expect(fetchMock).toHaveBeenCalledTimes(3); // no polling while ok
    unsubscribe();
  });

  it('while down, asks at once when the browser is back online or the app visible again', async () => {
    const fetchMock = healthAnswers('reject');
    await suspect();

    window.dispatchEvent(new Event('online'));
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it('does not ask on online or visibility while ok', async () => {
    const fetchMock = healthAnswers(200);

    window.dispatchEvent(new Event('online'));
    document.dispatchEvent(new Event('visibilitychange'));
    await vi.advanceTimersByTimeAsync(0);

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('checks when the browser goes offline', async () => {
    const fetchMock = healthAnswers('reject');

    window.dispatchEvent(new Event('offline'));
    await vi.advanceTimersByTimeAsync(0);

    expect(fetchMock).toHaveBeenCalledWith('/api/health', expect.anything());
    expect(getConnection()).toBe('down');
  });

  it('stops calling a recovery callback once it unsubscribes', async () => {
    healthAnswers(200);
    const recovered = vi.fn();
    onCheckOk(recovered)();

    await suspect();

    expect(recovered).not.toHaveBeenCalled();
  });
});
