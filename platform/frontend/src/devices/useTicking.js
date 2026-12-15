import { useSyncExternalStore } from 'react';

// One 1 s timer shared by every ticking value on the page, stopped while the tab is hidden (nobody
// sees the numbers move; a visible tab starts again from the real time).
const listeners = new Set();
let timer = null;
let now = Date.now();

function tick() {
  now = Date.now();
  listeners.forEach((listener) => listener());
}

function start() {
  if (timer === null && !document.hidden) {
    tick();
    timer = setInterval(tick, 1000);
  }
}

function stop() {
  clearInterval(timer);
  timer = null;
}

function onVisibility() {
  if (document.hidden) stop();
  else start();
}

function subscribe(listener) {
  listeners.add(listener);
  if (listeners.size === 1) {
    document.addEventListener('visibilitychange', onVisibility);
    start();
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      document.removeEventListener('visibilitychange', onVisibility);
      stop();
    }
  };
}

const getNow = () => now;

// When each answer arrived: the query hands out a new object for every answer that differs
// (state_age_s always does), so the first time an object is seen is its arrival, the same for every
// component that shows it.
const arrivals = new WeakMap();

function receivedAt(device) {
  if (!arrivals.has(device)) arrivals.set(device, Date.now());
  return arrivals.get(device);
}

// Seconds since a device's stored state was read from the board: its age when the answer arrived
// (`state_age_s`) plus the time since. A new answer (a refetch, a command) restarts the count.
export function useStateAge(device) {
  const current = useSyncExternalStore(subscribe, getNow);
  const since = device ? Math.max(0, (current - receivedAt(device)) / 1000) : 0;
  return (device?.state_age_s ?? 0) + since;
}

// Counters that move without a `rev` change, advanced every second between two reads of the board
// (pushing boards are read only every HEARTBEAT_S). Undefined when the board does not report them.
export function useTicking(device) {
  const age = Math.floor(useStateAge(device));
  const state = device?.state ?? {};
  const add = (value) => (typeof value === 'number' ? value + age : undefined);
  const remaining = state.light?.remaining_s;
  return {
    sinceS: add(state.door?.since_s),
    remainingS: typeof remaining === 'number' ? Math.max(0, remaining - age) : undefined,
    uptimeS: typeof device?.uptime_s === 'number' ? device.uptime_s + age : undefined,
  };
}
