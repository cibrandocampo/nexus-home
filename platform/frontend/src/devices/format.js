// Reading a board's state and formatting its times for people.

// An entity's value from its `state` path in /info, e.g. "door.state" or "wifi.rssi".
export function valueAt(state, path) {
  return path.split('.').reduce((value, key) => (value == null ? undefined : value[key]), state);
}

// A span of seconds in words, the two largest units ("2 hr, 5 min"), in the given language.
export function formatSeconds(seconds, locale) {
  const total = Math.max(0, Math.floor(seconds));
  const units = {
    days: Math.floor(total / 86400),
    hours: Math.floor((total % 86400) / 3600),
    minutes: Math.floor((total % 3600) / 60),
    seconds: total % 60,
  };
  const used = Object.entries(units).filter(([, n]) => n > 0);
  if (used.length === 0) {
    // An all-zero duration formats as an empty string unless the seconds are asked for.
    return new Intl.DurationFormat(locale, { style: 'short', secondsDisplay: 'always' }).format({
      seconds: 0,
    });
  }
  return new Intl.DurationFormat(locale, { style: 'short' }).format(
    Object.fromEntries(used.slice(0, 2)),
  );
}

// A date and time in the user's time zone. Times are always on the 24-hour clock, whatever the language (user
// decision 2026-12-24).
export function formatDateTime(iso, locale, timeZone) {
  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'short',
    hourCycle: 'h23',
    timeZone,
  }).format(new Date(iso));
}

// How long ago a moment was, in its largest unit ("5 minutes ago", "hace 2 horas", "now").
const UNITS = [
  ['year', 365 * 86400],
  ['month', 30 * 86400],
  ['day', 86400],
  ['hour', 3600],
  ['minute', 60],
  ['second', 1],
];

export function formatAgo(iso, locale, now = Date.now()) {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  const [unit, size] = UNITS.find(([, s]) => seconds >= s) ?? ['second', 1];
  return new Intl.RelativeTimeFormat(locale, { numeric: 'auto' }).format(
    -Math.floor(seconds / size),
    unit,
  );
}

// A WiFi signal (RSSI, dBm) in words and bars (0–4), for people who do not read dBm.
const SIGNAL = [
  [-55, 'excellent', 4],
  [-67, 'good', 3],
  [-80, 'weak', 2],
];

export function signalQuality(rssi) {
  const [, word, bars] = SIGNAL.find(([floor]) => rssi >= floor) ?? [null, 'poor', 1];
  return { word, bars };
}
