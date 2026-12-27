---
name: platform-api
description: REST conventions of the nexusHome platform API (`platform/`) — routes under /api, the error envelope and codes, pagination, auth headers, validation. Use when adding or reviewing endpoints.
---

# API Design

Paths are relative to `platform/`; run `make` targets from there.

## Routes

- Everything under `/api`; one router per package with its prefix (`/api/auth`, `/api/users`).
- Plural nouns, lowercase with hyphens, **no trailing slash** (`redirect_slashes=False`: `/api/users/`
  is a 404, not a redirect). Actions that are not CRUD are sub-paths: `POST /api/users/{id}/approve`,
  `/reject` and `/send-link`, `POST /api/auth/change-password`, `/setup` and `/password-link`. A singleton — something the platform has exactly one of, not a
  collection — takes a singular path: `GET /api/health`, `GET /api/system/status`,
  `/api/settings/access`.
- Integer ids (`/api/users/{user_id}`, `/api/devices/{id}`): users are an admin-only API, and every `user`
  can list all devices anyway, so enumeration is not a concern. Use opaque ids for a resource someone
  must not be able to enumerate.
- `/api/docs` and `/api/openapi.json` exist outside production only.

## Methods and statuses

| | |
|---|---|
| `GET` list/detail → 200 | `POST` create → 201 (with the resource) |
| `PATCH` partial update → 200 (with the resource) | `DELETE` → 204 |
| action endpoints → 200 with a body, or 204 | |

Errors in use:

| Status | Codes |
|---|---|
| 400 | `invalid_request`, `expired` (linking an account to SSO without a live trip behind it), `invalid_credentials`, `weak_password`, `same_password` (the first setup keeps the `.env` one), `invalid_link` (a link to choose a password that is used, old or wrong: which one is never said), `method_mismatch` (also a PIN proved the other way), `disposable_email`, `device_token_invalid` (on add), `device_token_required`, `invalid_duration` and the board's other `invalid_*` setting codes, `scan_too_large`, `invalid_scan_ranges`, `invalid_firmware` (not a .ota or .bin the board can take), `invalid_push` (a board's push is not `{device_id, state}` with an integer `rev`), `email_test_failed` (with `reason` and, when the server gave one, `smtp_code`) |
| 401 | `unauthorized`, `token_expired`, `refresh_in_progress` (another tab is rotating: retry) |
| 403 | `forbidden`, why an account cannot sign in (`approval_pending`, `method_off`, `not_activated`: it has no password yet, `setup_required`: the `.env` password only opens the first setup), `release_firmware` (only uploads are removed), `proof_required` (changing the PIN), `pin_wrong` (with `attempts_left`) |
| 404 | `user_not_found`, `device_not_found`, `entity_not_found`, `command_not_found`, `settings_not_supported`, `device_has_no_token`, `not_found`, `firmware_not_found` |
| 405 | `method_not_allowed` (wrong method on an existing route) |
| 409 | `email_taken`, `method_fixed` (an administrator moving an account to or from SSO, or creating one), `last_admin` (no administrator able to sign in would be left), `method_off` (an account given a way to sign in that is off), `no_link` (the account cannot use one), `no_site_url` (a link would lead nowhere), `cannot_delete_self`, `scan_in_progress`, `scan_ranges_missing`, `device_exists`, `device_offline`, `pin_not_set`, `pin_blocked` (opening a door, `auth/pin.py`), `door_busy` (passed through from the board), `device_mismatch` (another board at that host), `device_token_invalid` (stored token refused by the board), `device_token_unreadable` (`DEVICE_TOKEN_KEY` changed), `sync_in_progress`, `firmware_exists`, `update_in_progress` (a firmware update runs: the device takes no other request), `device_base_url_missing`, `device_base_url_unconfirmed` (a firmware update from an address nobody has proved; `can_accept`: whether `unconfirmed_address: true` may skip it), `push_unavailable` (take-over without an IPv4 address for the boards or on firmware that does not push) |
| 422 | `sso_not_configured` (the NAS has no connection data), `invalid_device_address` (`PATCH /api/settings/devices`), `validation_error`, `pin_required`, `not_a_device`, `invalid_params` (parameters on a command that takes none), `unknown_device_type`, `password_required` (the mail server's settings changed: its stored password only goes to the server it was stored for) |
| 413 | `file_too_large` (a firmware upload over `FIRMWARE_MAX_BYTES`; checked as the body arrives), `push_too_large` (a board's push over 8 KiB) |
| 429 | `rate_limited` (with `Retry-After`), `locked` (password lockout) |
| 500 / 503 | `internal_error` / `database_unavailable`, `email_not_configured` (a sign-in code or a link cannot be sent), `email_failed` (the mail server refused the link an administrator asked for) |
| 502 | `device_unreachable` (the board did not answer), `device_error` (it answered an unexpected error), `device_save_failed`, `device_token_unconfirmed`, `device_token_unchanged`, `github_unreachable` |

A Starlette `HTTPException` would map to `bad_request` (400) or the generic `http_error`; no endpoint
raises one — use `AppError`.

## Error envelope (every non-2xx answer)

```json
{"error": {"code": "email_taken", "message": "A user with this email already exists"}}
{"error": {"code": "validation_error", "message": "Invalid request",
           "details": [{"loc": ["body", "email"], "message": "..."}]}}
```

- Raise `AppError(status, code, message)` (`core/errors.py`); never `HTTPException` with a free text.
  An error raised from several places is a module constant made with `AppError.define(...)` (a class:
  each `raise` is a fresh instance); never a module-level `AppError(...)` instance, which keeps every
  traceback it was raised with (a test fails if one exists).
- `AppError(..., extra={...})` adds keys next to `code` and `message` when the client needs more than the code
  (`email_test_failed`: `reason`, `smtp_code`; `invalid_device_address`: `reason` `not_ipv4`, `not_private` or `port`). `details` stays what it is, a list of `{loc, message}`.
- `code` is stable `snake_case` and the frontend translates it (`login.errors.*`, `users.errors.*`,
  `profile.password.errors.*`) — add the three translations with every new code.
- `message` is for developers (English); never user data, SQL or tracebacks. Unhandled exceptions
  become `internal_error` with the traceback in the log only.

## Bodies

- Pydantic schemas per package (`schemas.py`): inputs named after the action or resource
  (`UserCreate`, `UserUpdate`, `LoginStart`, `AccessIn`), outputs end in `Out` / `Page` / `Result`
  (`UserOut`, `UserPage`, `LoginResult`).
  Output schemas list fields explicitly — never return a model with `password_hash`.
- Emails are normalised (`normalise_email`) and compared case-insensitively.
- Text inputs carry length limits and refuse NUL (`core/types.py`).
- Datetimes are ISO 8601 UTC. Booleans are booleans. Optional fields are present as `null`.

## Lists and pagination

`GET /api/users?q=&role=&state=&page=1&size=20` →

```json
{"items": [...], "total": 42, "page": 1, "size": 20}
```

`page` ≥ 1, `size` 1–100 (default 20). Filters are query parameters named like the field;
one with several values is repeated (`state=active&state=waiting`). Every list
endpoint is paginated.

## Auth

- `Authorization: Bearer <access token>` on every protected call. Routers use the aliases in
  `auth/deps.py`: `CurrentUser` (any active account), `RequireUser`
  (`require_role(Role.user)`: user or admin) and `RequireAdmin` (`require_role(Role.admin)`).
  `require_role` takes one minimum role; admin passes every check.
- `GET /api/auth/oidc/start` and `/callback` are page loads, not API calls: they always answer with a redirect (the callback to
  `/login?sso=<result>`), never JSON, except a 404 when no provider is set up. Results: `done`, `pending`, `link`, `denied`, `no_email`,
  `no_account`, `email_taken`, `email_changed`, `off`, `limited`, `unavailable`, `failed`.
- Session endpoints use the `refresh_token` cookie (path `/api/auth`) — only `/api/auth/refresh` and
  `/logout` read it.
- 401 means "refresh and retry once" to the client (`api/client.js` does it); 403 is final.
- Boards, not users, call `POST /api/devices/push/{instance_id}` (`devices/push.py`): the board's own
  bearer token (current, or the previous one of an unconfirmed rotation, which it then becomes), no
  session. Another instance id is a bare 404. It answers 204 (stored or not: an older `rev`), 202 when it
  stored nothing on purpose (an update runs, or a restart the poller is woken to read), and never calls
  the board (it is waiting for the answer).
- The same push arrives at `POST /r/{revision}/api/devices/push/{instance_id}` once an admin has saved an
  address for the boards: `revision` says which saved address it came through, and a push through the
  current one confirms it for that board (`devices.hub_confirmed`), also when the answer is a 202.

## Checklist for a new endpoint

- [ ] Role dependency; tests for anonymous (401), wrong role (403) and the happy path.
- [ ] Every `AppError` code has a test and a translation.
- [ ] Rate limit if it sends email, checks a secret or is expensive (`core/ratelimit.py`).
- [ ] Locks when it reads then writes shared rows (platform-backend → Concurrency).
- [ ] The frontend client function and its MSW handler in tests.
