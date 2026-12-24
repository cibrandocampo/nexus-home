# T073 — Settings page: end to end, bench board and docs

**Plan**: docs/plans/settings-page.md · **Depends on**: T072

## Objective
The whole change is proven on the production image and on a real board, and documented for whoever updates.

## Steps
1. **Simulator** (`platform/simulator`): check that it pushes at once to a new `hub_url`, forgets its last push while it is empty and otherwise repeats
   nothing, as `devices/garage-iot-controller/firmware/push.cpp`; correct it if not.
2. **New spec `network-settings.spec.js`**: change the networks and scan with them; save the same address again (a new revision) and see the boards
   confirmed; a wrong address: the row says so, the door still opens and closes, the update is
   refused; back, and confirmed again. `afterEach` restores both values through the API and waits until both
   boards are confirmed (the `push` spec counts them).
3. Adapt `navigation`, `email-settings` and `push` specs to the page.
4. **Upgrade by hand** on throwaway containers: a real 1.4.0 with boards → this image: values imported, no `hub_url` written; → change the address →
   `alembic downgrade d2b7f04e9c61` and 1.4.0 again: the boards push to the plain URL.
5. **Bench board** (`garage-33ad84`, free to use; never `garage-3562d4`): registered on a throwaway platform on the LAN: change the address, see it
   confirmed; to a web server that answers 200 to everything, see it reported and the update refused (**never update it from there**); back. Leave its
   settings as they were.
6. **Docs**: `docs/configuration.md`, `docs/deployment.md`, `README.md`, `.env.example` (both lines go), `CHANGELOG.md` Unreleased with upgrading and going
   back to 1.4.0, `platform-*` skills, `dev-workflow` if the dev address changes meaning.

## DoD
1. The full e2e suite green on the production image, twice for the new spec.
2. Steps 4 and 5 with their output in the evidence.
3. Docs name no variable that is no longer read, except as the import.
4. NEEDS USER: the page on a phone; on the NAS, both values imported.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | End to end | Playwright | `docs/tasks/evidence/T073/e2e.txt` | all green |
| 2 | Upgrade and back | docker | `docs/tasks/evidence/T073/upgrade.txt` | as step 4 |
| 3 | Bench | platform and board | `docs/tasks/evidence/T073/bench.txt` | as step 5 |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/` | New spec, three changed |
| `platform/simulator/` | Only if step 1 finds a difference |
| `platform/{CHANGELOG,README}.md`, `platform/docs/`, `platform/.env.example`, `.claude/skills/` | Docs |
