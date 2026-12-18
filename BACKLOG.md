# Backlog

Deferred low-impact items. Each has a summary, where it came from, and why it waits.

- **`source_reliability.report` ignores the upper bound of `now`.** It selects health samples newer than `now - 24h` but never caps them at `now`, so two runs with the same fixed `now` can differ while the relay keeps writing. Source: real-data equivalence check for the scorecard memory fix (2026-12-18). Deferred because it only affects the `sourceReliability24h` diagnostic, not ETA metrics, and the scheduled job always uses the current time anyway.
- **Scorecard memory still grows with history.** After the streaming fix, peak memory on production data is about 179 MB, and a synthetic test with 30 more days reached about 190 MB, against a 256 MB service cap. Source: same fix. Deferred because bounding the lookback would change what the report measures; that's the owner's decision.
- **Map tap targets below 44px.** Stop and bus markers, the popup close button and attribution links are smaller than 44px. Source: independent review of the transit-clean redesign (2026-12-18). Deferred because the redesign left these existing Leaflet and map-code sizes unchanged. Enlarging markers would change the map’s appearance and needs a separate design decision.
