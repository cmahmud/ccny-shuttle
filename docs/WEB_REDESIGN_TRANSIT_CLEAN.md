# Web Redesign: "Transit-App Clean" (`transit-v2.css`)

Branch: `design/transit-clean` · Visual revamp only (no changes to ETA logic, API contracts, polling cadence, or files outside `apps/web/` except this doc and the backlog).

## What changed and why

- **Phone-first hierarchy (`apps/web/transit-v2.css`, `apps/web/index.html`)**
  - At phone widths (`<=760px`), the selected stop and arrivals appear first, with the map directly below.
  - On desktop (`>=761px`), arrivals sit in the left primary column (`minmax(360px, 430px)`) and the sticky map sits on the right.
  - The DOM order inside `.main-grid` now matches the visual and keyboard tab order (`#stop-panel` before `#map-card`).
- **Glanceable arrival typography**
  - Replaced nested bordered/rounded cards with flat white surfaces and hairline `#E5E5E0` dividers.
  - Uses a system font stack, tabular figures (`font-variant-numeric: tabular-nums`), and one accent color (`#4A2FA8`, independent of official CCNY/CUNY branding).
  - The first live arrival (`is-next`) renders as the largest element on screen (`clamp(42px, 11vw, 52px)` on live, `clamp(36px, 9.5vw, 44px)` in amber on stale/projected states) with clock time directly beneath it.
  - Following arrivals render as a plain hairline-separated list (`24px` tabular minutes + `13px` clock time).
- **Compact single-row stop selector**
  - `#stop-tabs` is a single horizontal row of underline tabs (`height: 44px`, exact 44px tap target). Stop descriptors remain visible directly underneath `#stop-name`.
- **Single-line header and responsive links**
  - Collapsed the duplicate `"Shuttle tracker / City College of New York"` heading row (retained as `.sr-only` `<h1>` inside `.tracker-top` for semantics and screen readers).
  - Removed the `BETA` pill and tinted square icon chrome.
  - Desktop shows `Official tracker ↗` in the header; phone moves it into the footer (`footer-official-mobile`) so the link is never duplicated on one viewport and narrow phones stay uncluttered.
- **Tap targets and contrast (light theme only)**
  - The `44px × 44px` check covers page controls including stop tabs, page links, map actions and zoom buttons. Leaflet stop and bus markers, the popup close button and attribution links remain below 44px and are unchanged.
  - Audited computed text contrast across `360px`, `390px`, and `1280px`: minimum ratio `4.86:1` (WCAG AA compliant; zero failures).
- **Cache busting (`apps/web/service-worker.js`)**
  - Stopped loading `compact-v17.css` and `transit-v1.css` from `index.html`; left old versioned files in place.
  - Added `transit-v2.css` to `APP_SHELL` and bumped `CACHE_NAME` to `ccny-smart-shuttle-transit-v3`.
  - Updated `apps/web/tests/site.test.mjs` only where it asserted the old CSS filenames and old `CACHE_NAME`.

## What was removed as duplication

- **Header heading band** (`"Shuttle tracker / City College of New York"`): repeated the header wordmark and pushed arrival times down on phones. Collapsed into `.sr-only`.
- **Second visible status badge** (`#eta-status`): duplicated `#top-status` and arrival provenance labels. Kept in the DOM as `.sr-only` so JS updates, screen readers, and browser tests keep working without showing two competing status pills.
- **Decorative pills and chrome**: removed the `BETA` badge, rounded-square icon box, pill styling on `#top-status`, pill borders on `Experimental` and bus status conditions, and the redundant `"Minutes + clock time"` hint (self-evident from row format).
- **Stop-tab sublabels** (`Post Office`, `On request`, `Campus`, `Dunkin'`): hidden inside the tabs because `#stop-location` displays the full pickup description immediately below `#stop-name`.
- **Duplicate `Official tracker ↗` link**: toggled cleanly between header (desktop) and footer (phone) so each viewport shows exactly one instance.

## Honesty and integrity signals preserved

| Signal | Where it remains |
| --- | --- |
| Confirmed vs. delayed / last-reported GPS | `#top-status` (dot + text in header), `#map-update` below the map, `.vehicle-pin.last-seen` / `.historical-pin` markers, and `.historical-bus-row` list with `"Not live or confirmed inactive. Buses may have moved."` |
| `"Experimental"` arrival label | Inline plain amber text inside `.arrival-toolbar` (`"Upcoming arrivals Experimental"`) |
| `"Student tracker estimates · Not verified"` / stale / projection provenance | `#arrival-provenance` directly beneath `#arrival-rows`; stale and GPS-old projection rows use amber wash (`#FDF7EC`), left rule (`#C47F17`), `~` prefix, explicit `"GPS … old · not live"`, and never receive the `NEXT` tag |
| Source earliest/latest window | `.arrival-source-window` beneath clock time in each arrival row |
| Standing / inactive / unknown bus status | `.bus-condition` plain text in `#vehicle-list` rows (`Moving`, `Standing at stop`, `Inactive (reported)`, `Last: at stop`, `Last: inactive`, `Status unknown`) |
| Service advisories (holidays / closures) | `#service-advisory` flat left-rule notice above `#stop-tabs` with source link (`#service-advisory-link`) |
| Stale-data suppression | Unchanged JS logic in `compact-v22.js` and `arrival-ui-v3.js`; `#eta-hero` stays hidden when uncalibrated |
| Approximate stop area warning | `#stop-warning` plain text beside `#stop-directions` (`Find pickup area ↗`) |
| Approximate route attribution | `#map-route-source` below the map (`"Route via student tracker · approximate"`) + flat `.map-note` legend |
| Official tracker & student tracker links | `Official tracker ↗` (header on desktop, footer on phone) and `Student tracker ↗` (footer), alongside `Service details ↗` and `GitHub ↗` |
| Live announcements | `#live-line` (`aria-live="polite"`), `#service-advisory` (`aria-live="polite"`), `#arrival-rows` (`aria-live="polite"`), and `#vehicle-list` (`aria-live="polite"`) all retained |
