import { describe, expect, it } from 'vitest';

import { formatAgo, formatDateTime, formatSeconds, signalQuality, valueAt } from './format';

describe('device formats', () => {
  it('reads an entity value by its state path', () => {
    const state = { door: { state: 'open' }, wifi: { rssi: -60 }, night: false };

    expect(valueAt(state, 'door.state')).toBe('open');
    expect(valueAt(state, 'wifi.rssi')).toBe(-60);
    expect(valueAt(state, 'night')).toBe(false);
    expect(valueAt(state, 'light.state')).toBeUndefined();
  });

  it('shows the two largest units of a span', () => {
    expect(formatSeconds(0, 'en')).toBe('0 sec');
    expect(formatSeconds(45, 'en')).toBe('45 sec');
    expect(formatSeconds(125, 'en')).toBe('2 min, 5 sec');
    expect(formatSeconds(7300, 'en')).toBe('2 hr, 1 min');
    expect(formatSeconds(90061, 'en')).toBe('1 day, 1 hr');
    expect(formatSeconds(-5, 'en')).toBe('0 sec');
  });

  it('writes spans in the user language', () => {
    expect(formatSeconds(7300, 'es')).toMatch(/2 h/);
  });

  it('shows a time in the user time zone', () => {
    expect(formatDateTime('2026-11-27T10:00:00Z', 'en', 'Europe/Madrid')).toBe(
      'Nov 27, 2026, 11:00',
    );
    expect(formatDateTime('2026-11-27T10:00:00Z', 'en', 'UTC')).toBe('Nov 27, 2026, 10:00');
    expect(formatDateTime('2026-11-27T20:00:00Z', 'en', 'UTC')).toBe('Nov 27, 2026, 20:00');
    expect(formatDateTime('2026-11-27T00:30:00Z', 'en', 'UTC')).toBe('Nov 27, 2026, 00:30');
  });
});

describe('signalQuality', () => {
  it.each([
    [-30, 'excellent', 4],
    [-55, 'excellent', 4],
    [-56, 'good', 3],
    [-67, 'good', 3],
    [-68, 'weak', 2],
    [-80, 'weak', 2],
    [-81, 'poor', 1],
    [-100, 'poor', 1],
  ])('%i dBm is %s (%i bars)', (rssi, word, bars) => {
    expect(signalQuality(rssi)).toEqual({ word, bars });
  });
});

describe('formatAgo', () => {
  const now = Date.parse('2026-12-14T12:00:00Z');

  it('says how long ago, in the largest unit', () => {
    expect(formatAgo('2026-12-14T12:00:00Z', 'en', now)).toBe('now');
    expect(formatAgo('2026-12-14T11:59:30Z', 'en', now)).toBe('30 seconds ago');
    expect(formatAgo('2026-12-14T11:55:00Z', 'en', now)).toBe('5 minutes ago');
    expect(formatAgo('2026-12-14T09:10:00Z', 'en', now)).toBe('2 hours ago');
    expect(formatAgo('2026-12-13T12:00:00Z', 'en', now)).toBe('yesterday');
    expect(formatAgo('2026-10-01T12:00:00Z', 'en', now)).toBe('2 months ago');
    expect(formatAgo('2024-12-01T12:00:00Z', 'en', now)).toBe('2 years ago');
  });

  it("speaks the reader's language, and treats a clock ahead of ours as now", () => {
    expect(formatAgo('2026-12-14T10:00:00Z', 'es', now)).toBe('hace 2 horas');
    expect(formatAgo('2026-12-14T10:00:00Z', 'gl', now)).toBe('hai 2 horas');
    expect(formatAgo('2026-12-14T12:00:05Z', 'en', now)).toBe('now');
  });
});
