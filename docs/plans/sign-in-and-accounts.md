# Sign-in methods and accounts, with Synology SSO

Platform only, no firmware change.

## Context

People of the house already have an account on the Synology NAS. Nudge lets them in with it since PR #287 (OpenID Connect against SSO Server).
The platform takes the same model: **same rules, same outcomes, no new behaviour**. The reference is nudge at `ea4d78c`
(`backend/apps/users/{accounts,oidc,administration,password_link,views}.py`, `docs/nas-login.md`). **Protections the platform already has
stay**, also where nudge lacks them, unless this plan says otherwise.

## Decisions confirmed with the user (2026-12-27)

- **Scope: nudge's full model**, not only the button: SSO, access table, activation link, first administrator setup.
- **Waiting for approval as in nudge**: no session; the sign-in screen says that an administrator has to approve. This replaces role `none` and `/waiting`.
- **Door PIN of an SSO account**: changing it asks for a code sent by email, like the accounts that sign in with a code.
- Follow nudge's logic; do not invent.
- **Accounts without permissions today** become waiting, not deactivated.
- **Email is set up in production and stays**: depending on it for activation links and for the door PIN is accepted, with no way around it.

## Design

### Rules (from nudge)

- Each account has one method (`sso`, `otp`, `password`) and uses only that one. Provider down: a message, no fallback.
- Access table, in the database, one level per method: `off`, `login`, `signup` (register and wait), `signup_access` (register and enter). Password allows only the first two.
- Start: code and password on `login`, SSO on `signup`; SSO counts as `off` without its connection data.
- Account states: active; unfinished (`signup_pending`: code never entered, or password never set); waiting (`approval_requested_at`); deactivated.
- An unfinished code registration does not hold its email: an administrator's account or an SSO one replaces it.
- No change may leave zero administrators able to sign in: method on, and a password or an identity where the method needs one.
- These changes take the administrators' lock first, then the account's: role, active, method, deletion and the access table.
- An administrator cannot move an account to or from SSO. Its person moves it to SSO by linking; `restore_access` is the way back.

### SSO trip

- `GET /api/auth/oidc/start` → NAS → `GET /api/auth/oidc/callback` → `/login?sso=<result>`. Results: `done`, `pending`, `link`, `denied`, `no_email`, `no_account`, `email_taken`, `email_changed`, `off`, `limited`, `unavailable`, `failed`.
- The trip's state is in a signed cookie: HttpOnly, SameSite=Lax, path `/api/auth/oidc`, 10 minutes, spent on return. The refresh cookie stays Strict.
- Known identity (issuer + subject) and same email: in. Different email: refused until an administrator corrects it.
- New identity: registers according to the table. If an active code or password account has that email, `POST /api/auth/oidc/link/start` and `/link` ask once for its code or password and move it to SSO.
- `oidc_core` goes to `backend/app/oidc_core/` with the same logic, including the PKCE workaround for Synology, in this project's format; its tests go to `backend/tests/test_oidc_core.py`. It blocks, so it runs in a thread. New dependency: `requests`.
- Settings: `OIDC_DISCOVERY_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_PROVIDER_NAME` (Synology). With them set, production refuses to start if discovery is not https or `SITE_URL` is still the default.
- `OIDC_ALLOW_HTTP` (false) exists only for the e2e stack, which runs the production image over http.

### Accounts and administration

- `/api/settings/access` (GET, PATCH; admins): the access table.
- `/api/users`: adds state, NAS username and request date, a `state` filter, email change, `approve`, `reject` and `send-link`. `set-password` and passwords typed by an administrator go away.
- Activation link: signed, 3 days, void once the password, the email or the last sign-in changes; it travels after `#`. `POST /api/auth/password-link` sets the password and signs in. Also used for a forgotten password, sent by an administrator.
- First administrator: the `.env` password only opens a setup form (`POST /api/auth/setup`: name, email, new password). Administrators that exist today are not affected.
- `python -m app.users.restore_access <email>`: turns passwords on, makes that administrator a password account and prints a link.
- A link is never sent to nowhere: with `SITE_URL` still at its default in production, `409 no_site_url`, as in nudge. Without a mail server, creating a password account or sending a link answers `email_not_configured` before anything is saved.
- The approval email is best effort: if it fails, the approval stands.
- Sessions end when the password is set by link, the method changes, the account is linked to SSO or `restore_access` runs, besides today's cases (deactivated, demoted, password changed). Today's `cannot_delete_self` stays.
- A right code spends the older ones too, and changing an account's email deletes its pending codes.
- `change-password` refuses accounts that do not sign in with a password.

### Screens (en, es, gl)

- Sign-in: SSO button, email form, or both, by what is on; linking, waiting and setup steps; `/activate`.
- Settings: "Ways to sign in" page; count of people waiting there and a mark on the Settings tab.
- Users: requests on top (approve, reject), then today's table with method and state. Today's visual system stays.

### Where the platform differs from nudge, and why

- No push to administrators when somebody waits: the platform has no web push. The count in Settings covers it.
- Emails are sent in the request, not by Celery. If one fails the account is kept and the answer says that the link was not sent.
- Nudge's session clean-up in the browser (offline queue, saved cache) has nothing to clean here.
- Sessions end on the changes listed above; nudge keeps them. Today a password set by an administrator already ends them.
- Unfinished sign-ups are still deleted after `UNVERIFIED_SIGNUP_DAYS`, now only unfinished accounts that use a code: never a password account waiting for its link. Nudge has no such clean-up.
- URLs without a final slash, and errors in the platform's envelope.

### Migration

- `none` and confirmed → waiting, with `approval_requested_at` = the account's creation; the upgrade note warns that somebody whose access was withdrawn shows up there too, and that rejecting deletes the account. `none` and never confirmed → unfinished if it uses a code, waiting if it has a password (an unfinished password account is one without a password); `none` and disabled → deactivated. All get role `user`; then `none` disappears.
- The refresh tokens of all of them are revoked, so that an old session does not come back with the approval.
- `email_verified_at` goes away: `signup_pending` says the same.
- By hand, because Alembic does not detect them: the check constraints `ck_users_role` (phase 1) and `ck_users_authmethod` (phase 2).
- The access table accepts `sso` in its own check constraint from phase 1, although nothing writes it until phase 2.
- Going back works, with its release note, tested with one account of each kind:
  - Phase 1: waiting and unfinished → `none` and active, as 1.5.0 expects. `email_verified_at` is filled with the creation date except for unfinished code accounts; otherwise 1.5.0's clean-up would delete the people waiting.
  - Phase 2: an SSO account → a code account, since it has no password; identities and the `sso` row of the access table are deleted. The note mentions `restore_access`, in case codes were off.
- Everybody else keeps role, method and password. `ALLOW_SELF_SIGNUP` is no longer read: registration by email starts closed and is turned on in Settings (upgrade note).

## Scope

- **Included**: the above, with tests, a fake NAS for dev and e2e, a guide (`docs/nas-login.md`), configuration and upgrade notes, `deployment.md` (what needs email) and the `platform-*` skills.
- **Not included**: web push, NAS groups or roles, signing out of the NAS, "I forgot my password" on the sign-in screen, `oidc_core` as a shared package.

## Affected areas

- `platform/backend`: `auth/`, `users/`, `core/` (settings, signing, limits, clean-up of unfinished sign-ups), emails (activation, approved), one Alembic migration per phase.
- `platform/frontend`: sign-in, activation, settings, users, profile and door PIN; role `none` and the waiting page removed.
- `platform/e2e`, `platform/dev`: fake NAS; the global setup completes the first administrator, with a password different from the one in `.env`; a helper activates accounts from Mailpit. Rewritten: `signup`, and the specs that type a password for a new account (`password`, `door-pin`, `devices`, `navigation`, `profile`).
- `devices/`: none.

## Implementation order

Two phases, one PR each. Phase 1 can be released alone: its access table has no SSO row.

1. **Accounts** (`feat/sign-in-and-accounts-accounts`): states and migration; access table and its rules in today's sign-in; users API, protections, activation link, `restore_access`; first administrator; screens; e2e and docs.
2. **SSO** (`feat/sign-in-and-accounts-sso`): `oidc_core` and fake NAS; trip and registration; linking and door PIN; button and results; e2e, guide and skills.

## Testing strategy

- Backend: method × level × state for every way in; last administrator, with two changes at once; link used, expired or altered; migration of each kind of existing account; `oidc_core`'s own tests.
- Frontend: sign-in for each combination of methods; users and access.
- End to end, against the fake NAS: request, approval and entry; linking with a code and with a password; provider down; cancelled at the NAS.
- **By the user**: register the application in SSO Server and sign in with the real NAS, on a computer and in the installed app.

## Risks

- Platform and NAS usually fail together, and with only SSO on a broken SSO Server locks everybody out. Keep an administrator with a password; `restore_access` is the last resort.
- `signup_access` for SSO trusts the NAS's emails and gives access to the garage door at once. It is off by default and the screen says so.
- **Without a mail server** no password account can be created and no forgotten password reset (`restore_access` only helps administrators). An SSO account that blocks its door PIN cannot change it, so it cannot open the door from the app.
- Disabling somebody in DSM does not close their session here: deactivate them in Users too.
- The container must reach the NAS at its public https address.

## Refutation

First round: refuted, ten objections. The rules taken from nudge, the return from the NAS with a Strict cookie, the service worker, the CSP and the logs held. Fixed:

- Nudge's rules would have removed protections of the platform (sessions after a password reset): they stay by default.
- Migration: demoted people, live sessions, check constraints and going back were not covered.
- What stops working without a mail server was not said, nor were links to `localhost` prevented.
- `oidc_core` cannot be copied untouched: tests, format and imports.
- One-time codes, clean-up of sign-ups and the e2e specs affected are now spelled out.

Second round: the ten resolved except for two gaps in the migration, both fixed as the reviewer proposed: the access table's constraint and its `sso` row, and going back deleting the people waiting. The reviewer saw no need for a third round.

> **Phase 1 implemented** (2026-12-27, T074–T079, `feat/sign-in-and-accounts-accounts`). No deviation in the rules. Found on the way: a page is no longer remembered after a
> log out, for whoever signs in next. Phase 2 (Synology SSO) starts once this one is merged; the access table has no SSO row until then.

> **Phase 2 implemented** (2026-12-27, T080–T083, `feat/sign-in-and-accounts-sso`). No deviation in the rules. Differences with nudge in the browser: no text for "offline" next to the button (the connection
> layer covers the page) and no mark of the trip in `sessionStorage`. Pending on the user: the real NAS.
