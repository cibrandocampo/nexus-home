// Where the trip to the identity provider starts: a page load, not a request of the app.
export const SSO_START_URL = '/api/auth/oidc/start';

// The results of a trip (`/login?sso=<result>`) that lead to a step instead of a message.
const STEPS = { pending: 'waiting', link: 'linking' };

// What to say next to the button: how the trip ended, or why it does not start. Anything else
// reads as `failed`, also `done` without a session.
const NOTICES = {
  unavailable: 'login.sso.unavailable',
  denied: 'login.sso.denied',
  no_email: 'login.sso.noEmail',
  no_account: 'login.sso.noAccount',
  email_taken: 'login.sso.emailTaken',
  email_changed: 'login.sso.emailChanged',
  off: 'login.sso.off',
  limited: 'login.errors.rate_limited',
  // An account that was going to be linked: it took too long, SSO is off now, or no code can be sent.
  expired: 'login.sso.linkExpired',
  method_off: 'login.sso.off',
  rate_limited: 'login.errors.rate_limited',
  email_not_configured: 'login.errors.email_not_configured',
  use_button: 'login.sso.useButton', // the email typed is of an account that signs in with it
};

// The result is whatever the address says: only our own keys count.
const own = (table, key) => (Object.hasOwn(table, key) ? table[key] : null);
export const ssoStep = (result) => own(STEPS, result);
export const ssoNotice = (result) => own(NOTICES, result) ?? 'login.sso.failed';
