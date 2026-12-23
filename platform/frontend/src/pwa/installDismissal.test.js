import { afterEach, describe, expect, it, vi } from 'vitest';

import { DISMISS_KEY, dismiss, isDismissed } from './installDismissal';
import { getVersion } from './installStore';

const DAY = 24 * 60 * 60 * 1000;
const NOW = Date.UTC(2026, 11, 23, 12);

afterEach(() => vi.restoreAllMocks());

describe('install banner dismissal', () => {
  it('not dismissed by default', () => {
    expect(isDismissed(NOW)).toBe(false);
  });

  it('hidden for seven days, then offered again', () => {
    const before = getVersion();
    dismiss(NOW);
    expect(getVersion()).toBe(before + 1);
    expect(localStorage.getItem(DISMISS_KEY)).toBe(String(NOW));
    expect(isDismissed(NOW + 7 * DAY - 1)).toBe(true);
    expect(isDismissed(NOW + 7 * DAY)).toBe(false);
  });

  it('a value that is not a time counts as not dismissed', () => {
    localStorage.setItem(DISMISS_KEY, 'soon');
    expect(isDismissed(NOW)).toBe(false);
  });

  it('a storage that cannot be read counts as not dismissed', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied');
    });
    expect(isDismissed(NOW)).toBe(false);
  });

  it('a storage that cannot be written still hides it for this page', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('denied');
    });
    dismiss(NOW);
    expect(isDismissed(NOW + 30 * DAY)).toBe(true);
  });

  it('the page flag does not leak into the next test', () => {
    expect(isDismissed(NOW)).toBe(false);
  });
});
