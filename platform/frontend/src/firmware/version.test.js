import { describe, expect, it } from 'vitest';

import { compareVersions } from './version';

describe('version order', () => {
  it('sorts like the platform (semver)', () => {
    const versions = ['2.0.10', '2.0.9', '2.1.0-rc1', '2.1.0', '2.1.0-rc.10', '2.1.0-rc.2'];
    versions.push('2.1.0-beta', '2.1.0-rc', '1.9.9', '2.1.0-rc.2.1');

    expect([...versions].sort(compareVersions)).toEqual([
      '1.9.9',
      '2.0.9',
      '2.0.10',
      '2.1.0-beta',
      '2.1.0-rc',
      '2.1.0-rc.2',
      '2.1.0-rc.2.1',
      '2.1.0-rc.10',
      '2.1.0-rc1',
      '2.1.0',
    ]);
  });

  it('treats numbers before words and unknown forms as equal', () => {
    expect(compareVersions('1.0.0-1', '1.0.0-a')).toBeLessThan(0);
    expect(compareVersions('1.0.0-a', '1.0.0-1')).toBeGreaterThan(0);
    expect(compareVersions('1.0.0-a.b', '1.0.0-a.b')).toBe(0);
    expect(compareVersions('1.0.0+build', '1.0.0')).toBe(0);
    expect(compareVersions('dev', '2.0.6')).toBe(0);
    expect(compareVersions(undefined, null)).toBe(0);
  });
});
