// API client: JSON over fetch, access token in memory, one shared refresh on 401; network failures go
// to the connection store (connection.js).
import { suspect } from './connection';

const REFRESH_PATH = '/auth/refresh';
// Answers that must not trigger a refresh: they are the login and refresh calls themselves.
const NO_REFRESH = ['/auth/login/', REFRESH_PATH, '/auth/logout'];
export const REFRESH_RETRY_DELAY_MS = 300;

export class ApiError extends Error {
  // `extra`: any other key of the answer's error, e.g. why a test email failed.
  constructor(status, code, message, details, extra = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.extra = extra;
  }
}

let accessToken = null;
let refreshing = null;
let sessionEndHandler = () => window.location.assign('/login');

export const getAccessToken = () => accessToken;
export const setAccessToken = (token) => {
  accessToken = token;
};
// Called when the session cannot be refreshed (the app sends the user to the login page).
export const onSessionEnd = (handler) => {
  sessionEndHandler = handler;
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// A failure that is not the platform's answer: the network failed, or the reverse proxy answered for a
// platform it cannot reach (502/503/504 with its own error page, not the app's JSON envelope).
export const CONNECTION_PROBLEM = 'connection_problem';
export const isConnectionProblem = (error) => error?.code === CONNECTION_PROBLEM;

// A request still pending after this long makes the connection store check (it is not aborted).
export const SLOW_REQUEST_MS = 5000;
const PROXY_DOWN = new Set([502, 503, 504]);
// The platform's own 500/503 (a database outage answers internal_error on ordinary endpoints): health
// decides whether the app is usable; the error itself is kept.
const APP_DOWN = new Set([500, 503]);

async function toError(response) {
  let body = null;
  try {
    body = await response.json();
  } catch {
    // not JSON (proxy error page, empty body)
  }
  const error = body?.error;
  const envelope = typeof error?.code === 'string';
  if (!envelope && PROXY_DOWN.has(response.status)) {
    suspect();
    return new ApiError(response.status, CONNECTION_PROBLEM, response.statusText);
  }
  if (envelope && APP_DOWN.has(response.status)) suspect();
  const { code, message, details, ...extra } = error ?? {};
  return new ApiError(
    response.status,
    code ?? 'http_error',
    message ?? response.statusText,
    details,
    extra,
  );
}

// Every request of the app goes through here: a rejected or slow fetch asks for a check. A request
// cancelled by its own signal (TanStack Query cancelling a query) is not a connection problem.
async function request(url, init) {
  const slow = setTimeout(suspect, SLOW_REQUEST_MS);
  try {
    return await fetch(url, init);
  } catch (error) {
    if (init.signal?.aborted) throw error;
    suspect();
    throw new ApiError(0, CONNECTION_PROBLEM, error?.message ?? 'Network error');
  } finally {
    clearTimeout(slow);
  }
}

function send(path, { method = 'GET', body, headers, signal } = {}) {
  const init = { method, credentials: 'same-origin', headers: { ...headers }, signal };
  if (body instanceof FormData) {
    init.body = body; // multipart: the browser sets the Content-Type with its boundary
  } else if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  if (accessToken) init.headers.Authorization = `Bearer ${accessToken}`;
  return request(`/api${path}`, init);
}

// Shared by every request waiting on it: never takes one request's signal.
async function refreshOnce() {
  for (let attempt = 1; ; attempt += 1) {
    const response = await request(`/api${REFRESH_PATH}`, {
      method: 'POST',
      credentials: 'same-origin',
    });
    if (response.ok) {
      const data = await response.json();
      accessToken = data.access_token;
      return data;
    }
    const error = await toError(response);
    // Another tab rotated the cookie a moment ago: its new cookie arrives shortly, try again once.
    if (error.code === 'refresh_in_progress' && attempt === 1) {
      await sleep(REFRESH_RETRY_DELAY_MS);
      continue;
    }
    if (error.status === 401) accessToken = null; // the session is over
    throw error;
  }
}

// One refresh at a time: shared by the requests of this tab and, where the browser supports
// Web Locks, serialised across tabs. Only a 401 ends the session (once, however many requests
// were waiting); a network error, 5xx or 429 is a temporary failure and keeps it.
export function refreshSession() {
  if (!refreshing) {
    const run = () => refreshOnce();
    const locked = globalThis.navigator?.locks?.request('auth-refresh', run) ?? run();
    refreshing = locked
      .catch((error) => {
        if (error instanceof ApiError && error.status === 401) sessionEndHandler();
        throw error;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

async function parse(response) {
  if (response.status === 204) return null;
  return response.json();
}

export async function api(path, options) {
  let response = await send(path, options);
  if (response.status === 401 && !NO_REFRESH.some((prefix) => path.startsWith(prefix))) {
    const unauthorized = await toError(response);
    try {
      await refreshSession();
    } catch (error) {
      throw error.status === 401 ? unauthorized : error;
    }
    response = await send(path, options);
  }
  if (!response.ok) throw await toError(response);
  return parse(response);
}
