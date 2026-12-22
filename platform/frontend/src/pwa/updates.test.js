import { UPDATE_EVERY_MS, watchForUpdates } from './updates';

function setVisibility(state) {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
  document.dispatchEvent(new Event('visibilitychange'));
}

describe('watchForUpdates', () => {
  let stop;

  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    stop?.();
    stop = undefined;
    setVisibility('visible');
    vi.useRealTimers();
  });

  it('checks for a new release when the app becomes visible again', () => {
    const registration = { update: vi.fn().mockResolvedValue(undefined) };
    stop = watchForUpdates(registration);

    setVisibility('hidden');
    expect(registration.update).not.toHaveBeenCalled();
    setVisibility('visible');
    expect(registration.update).toHaveBeenCalledTimes(1);
  });

  it('checks every hour while the app stays open', () => {
    const registration = { update: vi.fn().mockResolvedValue(undefined) };
    stop = watchForUpdates(registration);

    vi.advanceTimersByTime(UPDATE_EVERY_MS - 1);
    expect(registration.update).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(registration.update).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(UPDATE_EVERY_MS);
    expect(registration.update).toHaveBeenCalledTimes(2);
  });

  it('ignores a check that fails while the platform is unreachable', async () => {
    const unhandled = vi.fn();
    process.on('unhandledRejection', unhandled);
    const registration = { update: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')) };
    stop = watchForUpdates(registration, { intervalMs: 10 });

    vi.advanceTimersByTime(10);
    setVisibility('visible');
    await vi.runAllTicks();
    await Promise.resolve();

    expect(registration.update).toHaveBeenCalledTimes(2);
    expect(unhandled).not.toHaveBeenCalled();
    process.off('unhandledRejection', unhandled);
  });

  it('stops checking once cleaned up', () => {
    const registration = { update: vi.fn().mockResolvedValue(undefined) };
    watchForUpdates(registration, { intervalMs: 10 })();

    vi.advanceTimersByTime(100);
    setVisibility('visible');
    expect(registration.update).not.toHaveBeenCalled();
  });

  it('does nothing without a registration', () => {
    stop = watchForUpdates(undefined);

    expect(() => {
      vi.advanceTimersByTime(UPDATE_EVERY_MS);
      setVisibility('visible');
    }).not.toThrow();
  });
});
