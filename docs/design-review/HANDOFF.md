# Redesign handoff checkpoint (2026-12-18)

The first worker (Gemini Neon) was paused at this point and the task handed to Gemini Helium. No production files were changed before the pause.

## Done
- Baseline captured: all 8 Playwright browser tests in `.github/workflows/web-browser-smoke.yml` **passed on the unmodified design**, so any later failure comes from the redesign.
- "Before" and "after" screenshots (`{before,after}-{live,delayed,advisory,unavailable}-{390,1280}.png`, mocked/simulated data only) are not committed. They're too large for the repo. The script writes them to `apps/web/design-review/`, which is gitignored. Key before/after images are in the PR description.
- `capture_screenshots.py` (this folder) produces them. Pass the prefix `before` or `after`:
  ```sh
  python3 -m http.server 9001 --directory apps/web &   # from repo root
  SHUTTLE_SITE_URL=http://127.0.0.1:9001/ /tmp/ccny-pw-venv/bin/python docs/design-review/capture_screenshots.py after
  ```
  `/tmp/ccny-pw-venv` already has `playwright==1.57.0` and Chromium. If it has been cleaned up, recreate it.

## Findings to carry forward
- The browser tests assert specific ids, including `#top-status-label`, `#eta-status` and `#arrival-provenance`. Keep those nodes in the DOM. Duplicated status can be **visually** removed (e.g. an `sr-only` class, or folded into the single primary status) without deleting the ids the tests and JS read. Only change a test where it asserts old styling or copy that the redesign changes on purpose, and keep what it checks.
- Neon's layout notes:
  - The header status band and the "Shuttle tracker / City College" heading row repeat each other and waste phone height. Collapse them.
  - Nested card borders and mismatched type sizes hide the arrival time. Use flat surfaces, hairline dividers and one large tabular-figure number.
  - Desktop: arrivals on the left as the primary column, map on the right.

## Remaining
Everything in the original brief from "Direction" onward: the new `transit-v2.css`, `index.html` restructure, service-worker `CACHE_NAME` bump and `APP_SHELL` update, all acceptance checks, after screenshots, and `docs/WEB_REDESIGN_TRANSIT_CLEAN.md`.
