# PIN to open the door

## Context

Opening the garage from the app takes two taps, so it can happen by mistake, or by somebody who picks up an unlocked phone. A
PIN asked every time makes opening a deliberate act. It ships in platform 1.4.0 with the email settings
(`docs/plans/email-settings-in-web.md`) and starts from `main` once that branch is merged. An earlier plan with this name was
lost before it was pushed; this one replaces it.

**It is a speed bump, not a lock** (user, 2026-12-24): "the aim is to slow the process down, not to add security, that depends on
the user's device. What we offer is that it takes longer and is harder to do by oversight." Choices below follow from it: the
simplest thing that stops a slip, no defence against somebody determined with the phone in their hand.

## Decisions confirmed with the user (2026-12-24)

| Topic | Decision | Why |
|-------|----------|-----|
| Whose PIN | One per user, mandatory: without a PIN the door cannot be opened from the platform | The history keeps saying who it was; one person's PIN touches nobody else |
| What asks for it | Only what is meant to open the door: `open`, and `toggle` (a raw pulse) | Closing and stopping stay as they are |
| How often | Every time, nothing remembered | Predictable; the PIN replaces the confirmation, so it adds no dialog |
| Creating it | In the app, by its owner, like a password; the first one needs no proof | Nobody has to wait for anything after the update |
| Changing or forgetting it | Validated with the password, or with a code sent by email (whichever the account signs in with) | Harder than typing a new one. The email may be open on the same phone: accepted |

## Decisions taken by default

- **Four digits**, any four: refusing `1234` would serve security, which is not the aim.
- **Five wrong PINs in a row block it** until its owner changes it with the password or a code. A right PIN resets the count.
  Everything else keeps working meanwhile, and so do the wall button and the remote.
- The platform checks it, not the board: no firmware change.

## Design

### Backend

- **Which commands**: on an entity of type `cover`, `open` and `toggle`. By entity type and not by board type, so a future gate
  has it from its first day. The API gives them per entity (`pin_commands`), always computed by the platform on a copy, whatever
  the board sends, so the frontend holds no list of its own.
- **Storage**: `users.pin_hash` (null: none), hashed like the passwords, and `users.pin_failures`. The signed-in user's own
  data carry `pin: "none" | "set" | "blocked"` in every answer that fills the frontend's session (sign-in, refresh, password change,
  `GET` and `PATCH /auth/me`, `PUT /auth/pin`: one schema); the administrators' list of users does not.
- **Command** (`POST /api/devices/{id}/entities/{entity}/{command}`): accepts `pin`. It is taken out of the parameters first, so it is
  never stored, sent to the board or logged; with a command that needs none it is ignored
  (one that is not four digits is a 422 `validation_error` everywhere, and not a failure). The order: the entity and command
  exist, the parameters are right, the board is online (an offline board costs no attempt), then the PIN:

  | Case | Answer |
  |------|--------|
  | No PIN created | 409 `pin_not_set` |
  | Blocked | 409 `pin_blocked` |
  | No `pin` in the body | 422 `pin_required`, not a failure |
  | Wrong | 403 `pin_wrong` with `attempts_left`; the fifth answers `pin_blocked` |

  Never 401, which the web client takes for an expired session. The user's row is locked while it is checked (two guesses at once
  count as two; a user deleted or disabled meanwhile is refused) and committed before the board is called. Refusals go to the audit
  trail with their code; the history only credits commands that worked, so they name nobody.
- **`PUT /api/auth/pin`**: `pin`, plus `password` or `code` when one already exists (blocked included), else 403 `proof_required`.
  The new PIN is validated before a code is spent. It clears the failures and answers the user. A wrong password counts for the
  sign-in lockout that already exists.
- **`POST /api/auth/pin/code`**: emails a code to the signed-in user, with its own text. The codes are the ones for signing in (single
  use, 10 minutes, five attempts), so the email says not to share it. Its limit is its own (3 an hour per user): the sign-in one
  can be used up by anybody who knows the address.

### Frontend

- **Opening**: the dialog "Open Garage?" asks for the PIN with the phone's number pad; the fourth digit sends it. The dialog stays
  open until the answer.

  | Answer | The dialog |
  |--------|-----------|
  | Done | Closes |
  | `pin_wrong` | Empties the field, says how many attempts are left, focus back in the field |
  | `pin_not_set`, `pin_blocked` | Changes to creating or changing the PIN, whatever this browser believed (it may have been done on another device) |
  | Board errors, `rate_limited` | Shows the error in the dialog; the PIN can be typed again |
  | `connection_problem` | Says that the door may be moving; nothing is sent again by itself |

  No toast repeats what the dialog says. Closing and stopping: exactly as today, with their confirmation.
- **No PIN yet**: the same dialog offers to create it (new PIN, twice) and returns to the question; the door never opens from the
  creation itself.
- **Changing it**: first the new PIN twice, then the proof (password, or "Send me a code"), in separate steps, so that the browser
  does not take the PIN for a new account password. The proof goes last because both travel in one request: a wrong one is
  explained in the step that asks for it, without typing the PIN again.

  | Answer | The dialog |
  |--------|-----------|
  | `proof_required` (a PIN was created on another device) | Goes on to the proof step |
  | `invalid_credentials`, `locked`, `rate_limited` | Shown in the proof step |
  | `email_not_configured` | Says to ask an administrator, who can give the account a password |

  The field is masked with CSS and is not of type `password`, for the same
  reason: a PIN filled in by the browser would defeat the purpose.
- **Profile**: "PIN to open the door", with Create or Change, for users and administrators (accounts waiting for access see no doors).
- English, Spanish and Galician; light, dark and 360 px; keyboard and screen reader.

## Scope

### Included
Backend, frontend, end-to-end, docs, changelog, skills, and release 1.4.0 with the email settings.

### Not included
- Firmware: the board's own page and API keep working with the token alone.
- A PIN for closing, stopping, lights, settings or firmware updates; a choice per device; fingerprint or face.
- Home Assistant: its integration will decide what it asks.
- Tightening `change-password`, which lets an account that signs in with a code set a first password with only its session: it
  matters for security, not for this. Kept as a separate point for a security review.

## Affected areas

| Area | Impact |
|------|--------|
| `platform/backend` | `users` (columns), `auth` (PIN endpoints, own profile), `devices` (`commands`, schemas), an email template, one migration after `e5a91c3d7b20` |
| `platform/frontend` | `DoorControl`, a PIN dialog, `ProfilePage`, i18n |
| `platform/e2e` | Opening with a PIN; the existing specs that open the door |
| Docs and skills | `CHANGELOG`, `platform-api`, `platform-security` (what the PIN is and is not) |

## Implementation order

1. Email settings merged; this branch updated from `main`.
2. Backend: storage, creating, changing and checking the PIN.
3. Frontend: the dialog, creating and changing, the profile.
4. End-to-end, docs, changelog.
5. Release 1.4.0 (with the user's OK), then the NAS.

## Testing strategy

- Backend: every row of the table; the board is never called without a right PIN; the PIN is in no stored row, log or answer;
  parallel wrong guesses never exceed five; an offline board costs no attempt; migration both ways.
- Frontend: every row of the dialog's table, focus, and that closing and stopping do not change.
- End-to-end on the production image with the simulated board: create, open, block, change with a password and with an emailed code.
- The user, on their phone: the number pad, and that the browser does not offer to save the PIN.

## Risks and accepted limits

- **After updating, nobody opens from the app until they create their PIN**: a few seconds, once. The remote and the wall button do
  not change. The changelog says so.
- **It does not stop somebody determined with an unlocked phone**: they can create the first PIN, read an emailed code, or, as an
  administrator, use the board's own page with its token. Accepted: see Context.
- **`close` can briefly raise the door**: one stopped while closing first moves up for about a second, and with a broken sensor a
  close is a plain pulse. As today, with its confirmation.
- **A code account needs working email to change a forgotten PIN**, as it does to sign in.
- **An app left open during the update** sends no PIN: a generic error until it reloads itself. The door does not open.

## Refutation

Round 1 (2026-12-24): REFUTED, 14 objections. The user then settled the aim (a speed bump), which answers several.

| # | Objection | Resolution |
|---|-----------|------------|
| O1, O7, O8 | An open session, above all an administrator's, has other ways to a new PIN or to the door | Accepted limit; the `change-password` change left this plan |
| O2 | The emailed code can be read on the same phone | Accepted by the user |
| O3 | Stop asks for confirmation today, against the plan's table | It stays as today; table corrected |
| O4 | The browser may save or fill in the PIN | Not a `password` field; proof and PIN in separate steps; check on a phone |
| O5, O6 | Stale PIN state, and errors with no defined behaviour | The server's answer decides; table per error |
| O9 | Order of checks | Written above |
| O10 | HMAC with a derived key is more than needed | Hashed like the passwords; no key involved |
| O11 | `close` can raise the door for a moment | Accepted limit, written down |
| O12, O13 | `pin_commands` from the board; PIN state in the list of users | Computed by the platform; only in one's own profile |
| O14 | Anybody could use up the hourly emails | A limit of its own |

Round 2 (2026-12-24): the design holds; three gaps, fixed in the text above.

| # | Objection | Resolution |
|---|-----------|------------|
| R1 | Errors while creating or changing the PIN had no defined behaviour | Second table |
| R2 | The proof came before the PIN, though both travel together | The proof goes last |
| R3 | The PIN's state would be missing after signing in or saving the profile | One schema for all the session's answers |
