import { act, renderHook } from '@testing-library/react';

import { garageState, makeDevice } from '../test/devices';
import { useTicking } from './useTicking';

function device({ since = 10, remaining = 3, uptime = 100, age = 0 } = {}) {
  return makeDevice({
    uptime_s: uptime,
    state_age_s: age,
    state: garageState({
      door: { since_s: since },
      light: { state: 'on', timed: true, remaining_s: remaining },
    }),
  });
}

function setHidden(hidden) {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}

describe('useTicking', () => {
  beforeEach(() => vi.useFakeTimers({ now: new Date('2026-12-15T12:00:00Z') }));
  afterEach(() => {
    setHidden(false);
    vi.useRealTimers();
  });

  it('advances the counters every second, the countdown stopping at 0', () => {
    const { result } = renderHook(({ d }) => useTicking(d), { initialProps: { d: device() } });
    expect(result.current).toEqual({ sinceS: 10, remainingS: 3, uptimeS: 100 });

    act(() => vi.advanceTimersByTime(2000));
    expect(result.current).toEqual({ sinceS: 12, remainingS: 1, uptimeS: 102 });

    act(() => vi.advanceTimersByTime(5000));
    expect(result.current).toEqual({ sinceS: 17, remainingS: 0, uptimeS: 107 });
  });

  it('counts the age the state already had when it arrived', () => {
    const d = device({ age: 4.6 });
    const { result } = renderHook(() => useTicking(d));

    expect(result.current).toEqual({ sinceS: 14, remainingS: 0, uptimeS: 104 });
  });

  it('starts again from a new answer', () => {
    const { result, rerender } = renderHook(({ d }) => useTicking(d), {
      initialProps: { d: device() },
    });
    act(() => vi.advanceTimersByTime(5000));
    expect(result.current.sinceS).toBe(15);

    rerender({ d: device({ since: 0, remaining: 120, uptime: 105 }) }); // a command's answer
    expect(result.current).toEqual({ sinceS: 0, remainingS: 120, uptimeS: 105 });

    act(() => vi.advanceTimersByTime(1000));
    expect(result.current.sinceS).toBe(1);
  });

  it('stops in a background tab and catches up when it is shown again', () => {
    const d = device();
    const { result } = renderHook(() => useTicking(d));
    act(() => setHidden(true));

    act(() => vi.advanceTimersByTime(3000));
    expect(result.current.sinceS).toBe(10);
    expect(vi.getTimerCount()).toBe(0);

    act(() => setHidden(false));
    expect(result.current.sinceS).toBe(13);
  });

  it('leaves out what the board does not report', () => {
    const d = makeDevice({ uptime_s: null });
    d.state = { rev: 1 };

    const { result } = renderHook(() => useTicking(d));

    expect(result.current).toEqual({
      sinceS: undefined,
      remainingS: undefined,
      uptimeS: undefined,
    });
  });

  it('shares one timer and stops it when nothing ticks', () => {
    const d = device();
    const first = renderHook(() => useTicking(d));
    const second = renderHook(() => useTicking(d));
    expect(vi.getTimerCount()).toBe(1);

    first.unmount();
    second.unmount();

    expect(vi.getTimerCount()).toBe(0);
  });
});
