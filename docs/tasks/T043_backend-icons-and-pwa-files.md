# T043 — Backend: serve `/icons/*` and the PWA files with the right types and caching

**Plan**: docs/plans/pwa.md · **Depends on**: T042

## Context
`platform/backend/app/spa.py` serves top-level build files with `Cache-Control: no-cache` and falls back to
`index.html` for any other non-API path. The icons live in `/icons/` (T042), a sub-folder: today
`/icons/pwa-192x192.png` would answer `index.html`, and Workbox would precache HTML as the icons. The worker
(`/sw.js`) and the manifest (`/manifest.webmanifest`) arrive in T044 as top-level files: they are already
served with `no-cache`, their types must be right.

## Objective
`/icons/<file>` serves the exact file from the build's `icons/` folder with `no-cache`; an unknown icon is a
JSON 404 (never `index.html`); nothing outside that folder is ever served; `/sw.js`,
`/manifest.webmanifest`, `.png`, `.ico`, `.svg` get the right `Content-Type`; the CSP is unchanged and pinned.

## Step 1 — `spa.py`
- Add `/icons/` handling in `spa_response`: for a path `/icons/<name>` where `<name>` has no further `/`, resolve
  `static_dir / "icons" / name`; serve it with `Cache-Control: no-cache` only if its parent is exactly the
  resolved `icons` folder and it is a file; otherwise return `None` (the JSON 404 envelope, like `/assets/`
  misses). Keep the NUL-byte guard before any filesystem call. Paths with sub-folders under `/icons/` → `None`.
- Update the module docstring (which paths keep the JSON 404), and the two skills that describe the SPA
  serving: `.claude/skills/platform-architecture/SKILL.md` (every other GET falls back to `index.html`) and
  `.claude/skills/platform-security/SKILL.md` ("Only direct children of the build dir").
- Types: `FileResponse` guesses them from the image's Python (`mimetypes`). The refuter checked the image's
  Python maps `.webmanifest` → `application/manifest+json`, `.js` → `text/javascript`, `.ico`, `.png`, `.svg`
  correctly; if a test shows otherwise, register the type with `mimetypes.add_type` at import, with a comment.

## Step 2 — Tests (`platform/backend/tests/test_production.py`, next to the existing SPA tests)
Extend the `built` fixture with `sw.js`, `manifest.webmanifest`, `icons/pwa-192x192.png`, `icons/source.svg`
and `favicon.ico`, then:
- `/sw.js` → 200, a type starting with `text/javascript` (Starlette adds `; charset=utf-8`: assert with
  `startswith`), `no-cache`; `/manifest.webmanifest` → 200,
  `application/manifest+json`, `no-cache`; `/favicon.ico` → 200, an icon type.
- `/icons/pwa-192x192.png` → 200, `image/png`, `no-cache`, the file's bytes; `/icons/source.svg` →
  `image/svg+xml`.
- `/icons/missing.png` → 404 JSON envelope, not `index.html`; `/icons/a/b.png` → 404;
  `/icons/..%2Findex.html`, `/icons/%2e%2e/secret` and a NUL byte → never a file outside `icons/` (404).
- Other pages still fall back to `index.html` as before (existing tests stay green).
- CSP: the `Content-Security-Policy` header on `/` equals the current value (copy it from
  `app/core/headers.py`) and includes `default-src 'self'` and `script-src 'self'` (covers `manifest-src` and
  `worker-src`).

## DoD
1. From `platform/`: `make lint-backend coverage-backend` pass (one backend suite at a time).
2. The new tests fail on the code before Step 1 (at least the `/icons/` ones: run them once before the change,
   record the failure).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Red before the change | the new `/icons/` tests on the old `spa.py` | `docs/tasks/evidence/T043/red.txt` | they fail (index.html served) |
| 2 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T043/backend.txt` | pass, coverage threshold kept |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/spa.py` | Modify |
| `platform/backend/tests/test_production.py` | Modify |
| `.claude/skills/platform-architecture/SKILL.md` (the SPA fallback: `/icons/` is now served from its folder) | Modify |
| `.claude/skills/platform-security/SKILL.md` (static files: direct children of the build dir **and** of `icons/`) | Modify |
