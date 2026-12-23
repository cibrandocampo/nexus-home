import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { android, fireInstallPrompt, iphone } from '../test/install';
import { useInstallAction } from './useInstallAction';
import { useInstallPrompt } from './useInstallPrompt';

afterEach(() => vi.restoreAllMocks());

describe('useInstallPrompt', () => {
  it("re-renders when Chrome's dialog becomes available", () => {
    android();
    const { result } = renderHook(() => useInstallPrompt());
    expect(result.current).toMatchObject({ canInstall: true, hasNativePrompt: false });
    act(() => {
      fireInstallPrompt();
    });
    expect(result.current.hasNativePrompt).toBe(true);
    expect(result.current.platform).toBe('android-chromium');
  });

  it('re-renders after "Not now"', () => {
    iphone();
    const { result } = renderHook(() => useInstallPrompt());
    expect(result.current.dismissed).toBe(false);
    act(() => result.current.dismiss());
    expect(result.current.dismissed).toBe(true);
  });

  it('re-renders when the app gets installed', () => {
    android();
    const { result } = renderHook(() => useInstallPrompt());
    act(() => {
      window.dispatchEvent(new Event('appinstalled'));
    });
    expect(result.current.canInstall).toBe(false);
  });
});

describe('useInstallAction', () => {
  it("opens Chrome's dialog once, ignoring a second tap meanwhile", async () => {
    android();
    const event = fireInstallPrompt();
    const { result } = renderHook(() => useInstallAction());
    await act(async () => {
      await Promise.all([result.current.install(), result.current.install()]);
    });
    expect(event.prompt).toHaveBeenCalledTimes(1);
    expect(result.current.sheetOpen).toBe(false);
  });

  it('opens the steps where there is no dialog, and closes them', async () => {
    iphone();
    const { result } = renderHook(() => useInstallAction());
    await act(() => result.current.install());
    expect(result.current.sheetOpen).toBe(true);
    act(() => result.current.closeSheet());
    expect(result.current.sheetOpen).toBe(false);
  });

  it('opens the steps when the dialog cannot be shown', async () => {
    android();
    const event = fireInstallPrompt();
    event.prompt.mockRejectedValue(new Error('already used'));
    const { result } = renderHook(() => useInstallAction());
    await act(() => result.current.install());
    await waitFor(() => expect(result.current.sheetOpen).toBe(true));
  });
});
