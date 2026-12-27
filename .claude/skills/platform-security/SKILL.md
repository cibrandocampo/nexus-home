---
name: platform-security
description: Security model of the nexusHome platform (`platform/`) (sessions, cookies, roles, rate limits, headers, secrets, logs) and the checklist to run before committing. Use before any commit that touches auth, user input, data access, endpoints, dependencies, headers or deployment. For a full audit use the security-audit skill.
---

# Security

Paths are relative to `platform/`; run `make` targets from there.

## The model — keep it intact

| Area | What is in place | Where |
|---|---|---|
| Access token | JWT HS256, 15 min, **memory only** in the SPA, `Authorization: Bearer` | `core/security.py`, `api/client.js` |
| Refresh token | 256-bit random, stored SHA-256, rotated on every use, family revoked on reuse (10 s grace for parallel tabs); cookie `HttpOnly; SameSite=Strict; Path=/api/auth` (+ `Secure`) | `auth/sessions.py` |
| CSRF | Not needed: state-changing API calls need the Bearer header; the cookie is SameSite=Strict and only read by refresh/logout. The SSO trip is bound to its browser by `state` and its cookie | — |
| Login | Email code (6 digits, hashed, 10 min, 5 attempts) or password (bcrypt 12); lockout 5 failures / 15 min under a row lock. Which methods are open is stored (`sign_in_methods`, edited at `/api/settings/access`); turning one off does not end open sessions. When nobody new can register, the email step says when no account exists (`user_not_found`), and an account that cannot enter is told why — an accepted usability trade-off, limited by the per-IP rate limit | `auth/router.py`, `auth/otp.py` |
| Cookie `Secure` | Follows `COOKIE_SECURE` (true by default; false only for plain-HTTP setups such as e2e) | `auth/sessions.py` |
| Sign-up | By emailed code, when its level is `signup` (the account waits for an administrator, with no session) or `signup_access` (it enters). Never with a password; disposable domains blocked; unconfirmed sign-ups deleted after 7 days | `auth/`, `core/scheduler.py` |
| SSO (the NAS) | OpenID Connect, code flow with PKCE. `app/oidc_core` checks issuer, https, asymmetric signature, audience, `azp`, expiry and nonce, and follows no redirect; it comes from nudge, imports nothing of `app`, and a fix goes to both. The trip lives in the cookie `nexus_oidc` (signed for one purpose, HttpOnly, SameSite=Lax, `/api/auth/oidc`, 10 min, spent on every return). An account is found by issuer and subject **and** must have the same email: the NAS may give a username to somebody else. The NAS does not prove emails: an account that has it moves to SSO only with its own code or password, under the same lockout and limits as signing in. The identity comes from the cookie, never from a body. An administrator cannot move an account to or from SSO | `auth/oidc.py`, `oidc_core/`, `users/accounts.py` |
| Password link | Lets a person choose their password: once, 3 days, by email. Signed and stored nowhere: a new password, a new email or a sign-in voids it; travels after the `#`, so no server or proxy logs it; never in our log. Every bad link answers the same (`invalid_link`). `python -m app.users.restore_access` prints one on the server's console for an administrator who cannot get in | `users/password_link.py`, `users/restore_access.py` |
| First administrator | The `ADMIN_PASSWORD` of `.env` opens only the first setup, where they choose another; then it opens nothing | `auth/router.py`, `users/bootstrap.py` |
| Roles | `user` < `admin`, checked server-side on every route (`require_role`). One administrator able to sign in always remains: active, method on, with a password or an identity if its method needs one; checked under a lock on all of them for role, access, method, deletion and the methods table | `auth/deps.py`, `users/accounts.py` |
| Rate limits | Per IP: login start (10/h), code/password check (10/min), refresh (30/min), password link (10/min), SSO trips (30/min, two hits each); the first setup counts as a password check. Per account: code emails (3/h), password change (5/h), links to choose a password sent by an admin (20/h), device add or host change (20/h), scan (30/h), device commands (30/min), device token rotate, reveal or re-enter (20/h), firmware syncs and uploads (30/h), firmware updates started (20/h), test emails (5/min), emailed codes to change the PIN (3/h). Board pushes: per IP before anything else (120/min), per device once authenticated (60/min) | `core/ratelimit.py` |
| Board pushes | `POST /api/devices/push/{instance_id}`: the instance id (16 hex, random, stored once) only routes; the board authenticates with its bearer token, compared in constant time with the decrypted stored one (or the previous one of an unconfirmed rotation, swapped in without calling the board). Body ≤ 8 KiB, checked as it arrives; the state must be storable (no NUL, no lone surrogate). Refusals are logged with the device id and IP, never the token. Each push carries the token to the address set in Settings: only private IPv4 networks can be saved there, and no board is updated from an address that a push has not proved (`devices/link.py`). Plain HTTP on the LAN like the update downloads (the board cannot do TLS) | `devices/push.py` |
| Requests to boards | Every one but `GET /health` carries the board's token, reads and polls included, in clear: plain HTTP on the LAN (the board cannot do TLS), an accepted risk. Before the token goes to an address, the board there must say it is the registered one (`GET /health`, or `/info` before 3.0.0), and again after any failure at that address, so a board that took over another's IP never receives it. That id is a claim, not a proof: it stops mistakes, not an attacker on the LAN. A refused token sets `token_refused`: the device stays online with a notice, and an admin enters the new one | `devices/client.py`, `devices/poller.py` |
| Firmware updates | Admins start them (`POST /api/devices/{pk}/firmware`); the board downloads from `/api/firmware/download/{ticket}/<type>-<version>.ota` with no credentials (its module takes only a URL): the ticket is random (128 bits), made for one update, revoked when it ends and at most 10 min old; any other path is a 404. Tickets appear in the access log; they are useless once the update ends. The address for the boards is plain HTTP on the LAN by design (the board cannot do TLS); the .ota carries a CRC the board checks | `firmware/updates.py`, `firmware/download.py` |
| Firmware | Admins only. Uploads: body capped while it arrives (`firmware/limits.py`, before the multipart parser spools to `/tmp`), `.ota` checked or `.bin` converted, stored under a name built from validated type and version. Releases: public repository over TLS, no token; `SHA256SUMS` and the .ota header checked (integrity, not authorship: whoever can publish a release can ship firmware) | `firmware/` |
| Client IP | `X-Forwarded-For` only from `TRUSTED_PROXIES`; uvicorn runs with `--no-proxy-headers` | `core/ratelimit.py`, `backend/entrypoint.sh` |
| Headers | CSP (`script-src 'self'`, no inline scripts; `style-src 'unsafe-inline'` for Mantine), `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `COOP`; HSTS is the proxy's job | `core/headers.py` |
| Errors | Envelope only; unhandled errors → `internal_error`, traceback in the log | `core/errors.py` |
| Door PIN | A speed bump against slips, not a credential (user decision, 2026-12-24): four digits, bcrypt, five wrong ones in a row block it, changed with the password or an emailed code; the first one needs no proof. Checked under the user's row lock before the board is called; never stored with the command, sent to the board or logged | `auth/pin.py`, `devices/commands.py` |
| Mail password | Fernet with `DEVICE_TOKEN_KEY`, never in an answer or a log. It only goes to the server it was stored for: another host, port, security or user needs it typed again (`password_required`), in the test email too | `emails/router.py`, `core/crypto.py` |
| Logs | Ids only; no emails, names, codes, tokens; access log without query strings. A 500's traceback ends with the exception message, so exceptions raised on purpose never carry user input | `core/logging.py`, `core/errors.py` |
| Secrets | `SECRET_KEY` default or < 32 bytes refused in production; `.env` git-ignored | `core/config.py`, `app/preflight.py` |
| Static files | Only direct children of the build dir and of its `icons/`; NUL and traversal refused; an `/icons/` miss is a 404, never `index.html` | `app/spa.py` |
| Container | Non-root (uid 10001), read-only root fs, no capabilities, `no-new-privileges` | `Dockerfile`, `docker-compose.yml` |

## Checklist for every change

### Secrets
- [ ] No secret in code, tests, fixtures, commits, logs or task evidence. Test values are obviously fake.
- [ ] New secrets come from settings, documented in `.env.example` (placeholder) and `docs/configuration.md`.

### Input
- [ ] Every input has a type, length limit and format (Pydantic; `core/types.py`); NUL refused in text.
- [ ] No raw SQL built from input; SQLAlchemy expressions or bound parameters only.
- [ ] No user-controlled path, URL or template name reaches the filesystem, network or Jinja.

### Access
- [ ] Every new route has `current_user` or `require_role(...)`; tests for 401 and 403.
- [ ] Admin actions that could lock everyone out keep the last-admin guard.
- [ ] Rules that read then write run under the row locks (platform-backend → Concurrency).
- [ ] Endpoints that send email, check a secret or are expensive have a rate limit.

### Data exposure
- [ ] Output schemas list their fields; no hashes, tokens or internal flags.
- [ ] Error messages reveal nothing about other accounts beyond what the flow requires.
- [ ] Logs: ids, never personal data or secrets.

### Frontend
- [ ] No token or personal data in `localStorage`/`sessionStorage` (only UI preferences).
- [ ] No `dangerouslySetInnerHTML`, no inline `<script>`, nothing that needs a CSP exception.
- [ ] External links use `rel="noopener noreferrer"`.

### Dependencies and deployment
- [ ] New dependencies are necessary, maintained and pinned (`make lock` / lockfiles).
- [ ] Container hardening, CSP and headers unchanged unless the change is the point — then justified.

## How to apply

Read `git diff` line by line against the checklist. If something is uncertain, ask before committing.
Accepted risks are written next to the code and in the task file.
