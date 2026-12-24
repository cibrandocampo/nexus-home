# T067 — Door PIN: opening, creating and changing it in the web

**Plan**: docs/plans/door-open-pin.md · **Depends on**: T066

## Objective
Opening asks for the PIN in the dialog; a user without one creates it there or in the profile, and changes it with a proof.

## Step 1 — The field
`components/PinField.jsx`: four digits, number pad, not of type `password`, masked with CSS, no autofill, accessible name. The same component
for opening, creating and repeating.

## Step 2 — Opening (`DoorControl`)
When the asked command is in the entity's `pin_commands`: the dialog keeps its title and asks for the PIN; the fourth digit sends it. It
stays open until the answer, and follows the plan's first table. Its mutation has its own `onError` in the
`useMutation` options (passed to `mutate()` it would not stop the toast), opt-in: Close, Stop and the light keep theirs. Other
commands keep today's dialog, untouched. Only the user's own typing sends a command: never a retry.

## Step 3 — Creating and changing (`devices/PinSetup.jsx`)
New PIN twice (in two steps of the same form), then, only when a PIN exists, the proof: password, or "Send me a code" and its six digits.
Plan's second table for the errors; any other (`method_mismatch`, `internal_error`, `connection_problem`…) shows in the current step
with its text, or the generic one. The answer goes into the session (`AuthContext`: `savePin`, `sendPinCode`). From the door
dialog it returns to the question; it never opens the door by itself. The door dialog trusts the API's answer over the session's `pin`.

## Step 4 — Profile
A "PIN to open the door" row with Create or Change, for users and administrators, not for accounts waiting for access.

## Step 5 — Texts
en, es, gl; the same words for the same thing everywhere.

## DoD
1. ESLint, Prettier, full Vitest suite and build green; coverage of the new files 100 %.
2. Tests: every row of both tables; the fourth digit sends exactly one request; nothing is sent when closing the dialog; the field is not
   `type="password"`; close and stop unchanged; focus on the field when the dialog opens and after a wrong PIN; the profile row;
   Close still shows its toast. `HomePage.test.jsx` and the fixtures (`pin_commands`, the user's `pin`) follow.
3. Seen in a browser: light, dark, 360 px.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | eslint, vitest, vite build | `docs/tasks/evidence/T067/frontend.txt` | all green |
| 2 | Screens | Playwright on the production image | `docs/tasks/evidence/T067/*.png` | reviewed |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/{components,devices,pages,auth,i18n,test}` | Change, add |
| `.claude/skills/platform-frontend/SKILL.md` | The PIN dialog |

## Execution evidence
**Date**: 2026-12-24
**Files**: `components/{PinField.jsx,PinField.module.css,focusOnMount.js}`, `devices/{PinPrompt,PinSetup}.jsx`, `devices/DoorPin.test.jsx` — new;
`DoorControl.jsx`, `devicesApi.js`, `AuthContext.jsx`, `ProfilePage.jsx`, i18n and fixtures.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ESLint, Prettier, whole Vitest suite, build | `docs/tasks/evidence/T067/frontend.txt` | pass |
| 2 | Screens: light, dark, 360 px | `docs/tasks/evidence/T067/*.png` | reviewed |

### Decisions
- One text field and not four boxes: it is what works with the number pad, pasting and screen readers.
- After an error that is not a wrong PIN the focus stays in the field (the number pad stays open) and the alert is announced.
- "Change my PIN" is also in the opening dialog, so that a forgotten PIN does not need five wrong ones.

## QA — round 1: APPROVED (2026-12-24)
Every row of the plan's tables seen in Chromium on the production image. Its observations are dealt with: one command for two very fast
keys, no command while the dialog closes, the focus on "Send me a code", a pasted code with spaces.
