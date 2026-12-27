import { delay, http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';

export const unauthorized = () =>
  HttpResponse.json(
    { error: { code: 'unauthorized', message: 'Authentication required' } },
    { status: 401 },
  );

export const apiError = (status, code) =>
  HttpResponse.json({ error: { code, message: code } }, { status });

export function makeUser(overrides = {}) {
  return {
    id: 1,
    email: 'ana@example.com',
    first_name: 'Ana',
    last_name: 'Pérez',
    role: 'user',
    auth_method: 'otp',
    language: 'en',
    theme: 'system',
    timezone: 'UTC',
    pin: 'set',
    is_active: true,
    state: 'active',
    requested_at: null,
    created_at: '2026-01-01T00:00:00Z',
    last_login_at: null,
    ...overrides,
  };
}

// A browser that already has a session for `user` (the refresh cookie restores it).
export const withSession = (user = makeUser()) =>
  http.post('/api/auth/refresh', () => HttpResponse.json({ access_token: 'token', user }));

// GET /api/devices/{id}/firmware: Home Assistant's `update` entity.
export function noUpdate(overrides = {}) {
  return {
    installed_version: '2.0.6',
    latest_version: '2.0.6',
    release_summary: null,
    release_url: null,
    in_progress: false,
    update_available: false,
    last_update: null,
    ...overrides,
  };
}

// GET /api/system/status.
export function systemStatus(overrides = {}) {
  return {
    version: '1.4.0',
    started_at: '2026-12-14T09:00:00Z',
    devices: { total: 2, online: 2, push: 0, push_failing: 0 },
    poll_interval_s: 2,
    heartbeat_s: 60,
    firmware: {
      checked_at: '2026-12-14T11:55:00Z',
      ok: true,
      error: null,
      latest: { garage: '2.0.6' },
    },
    ...overrides,
  };
}

// GET /api/settings/email (admins): nothing set yet.
export function emailSettings(overrides = {}) {
  return {
    host: '',
    port: 587,
    security: 'starttls',
    username: '',
    sender: '',
    subject_prefix: '',
    password_set: false,
    password_unreadable: false,
    updated_at: null,
    ...overrides,
  };
}

// GET /api/settings/devices (admins): nothing set yet.
export function networkSettings(overrides = {}) {
  return {
    scan_ranges: [],
    device_base_url: null,
    address_problem: 'device_base_url_missing',
    boards: [],
    updated_at: null,
    ...overrides,
  };
}

// GET /api/auth/config: what the server allows before signing in.
export function authConfig(overrides = {}) {
  return { email_form: true, allow_self_signup: false, sso_name: null, ...overrides };
}

// GET /api/settings/access (admins).
export function accessSettings(levels = {}, accounts = {}, sso_configured = false) {
  return {
    levels: { sso: 'off', otp: 'login', password: 'login', ...levels },
    accounts: { sso: 0, otp: 1, password: 2, ...accounts },
    sso_configured,
  };
}

export const userPage = (items = [], total = items.length) => ({ items, total, page: 1, size: 20 });

// Defaults: nobody is logged in and sign-up is closed. Tests override with server.use(...).
export const server = setupServer(
  // The platform answers its health check: a failed request in a test asks it (api/connection.js).
  http.get('/api/health', () => HttpResponse.json({ status: 'ok' })),
  http.post('/api/auth/refresh', unauthorized),
  http.get('/api/auth/config', () => HttpResponse.json(authConfig())),
  http.get('/api/devices', () => HttpResponse.json({ items: [], total: 0, page: 1, size: 100 })),
  // A device with nothing to update (pages show the firmware next to the version).
  http.get('/api/devices/:id/firmware', () => HttpResponse.json(noUpdate())),
  http.get('/api/system/status', () => HttpResponse.json(systemStatus())),
  http.get('/api/settings/access', () => HttpResponse.json(accessSettings())),
  http.get('/api/users', () => HttpResponse.json(userPage())),
  http.get('/api/settings/email', () => HttpResponse.json(emailSettings())),
  http.get('/api/settings/devices', () => HttpResponse.json(networkSettings())),
);

// A health check that takes a while, as on a phone: the page lives through the check before the
// recovery (with the instant default, a short-lived error would never even be painted).
export const slowHealth = (ms = 400) =>
  http.get('/api/health', async () => {
    await delay(ms);
    return HttpResponse.json({ status: 'ok' });
  });

// A health check that answers only once `ready()` holds (a lazy section is on screen), and records
// `look()` at that moment: what the page shows while the platform is being checked.
export function healthWhile(ready, look) {
  const seen = [];
  const handler = http.get('/api/health', async () => {
    for (let waited = 0; !ready() && waited < 5000; waited += 50) await delay(50);
    await delay(100); // let React paint what the failure would show
    seen.push(look());
    return HttpResponse.json({ status: 'ok' });
  });
  return { handler, seen };
}
